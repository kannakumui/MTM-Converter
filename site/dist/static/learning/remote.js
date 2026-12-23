// Pure transport shared with the Worker. No database, model, UI or ambient
// permission. The caller selects approved synthetic entries and owns retries.
import {checkPrivacy, digest, trainable} from './backup.js';

export const MAX_CHANGES = 16;
export const PAGE_SIZE = 32;
export const MAX_BODY = 400 * 1024;
export const SHARE_SCHEMA = 'mtm-share/1';
const bytes = new TextEncoder();
const hash = s => typeof s === 'string' && /^[0-9a-f]{64}$/.test(s);
const natural = n => Number.isSafeInteger(n) && n >= 0;
const positive = n => natural(n) && n > 0;
const states = ['active','disabled','deleted'];
const messages = {
  ACCOUNT_MISMATCH:'当前登录账号与本机绑定的共享库不一致，已停止同步。',
  AUTH_REQUIRED:'请先使用原账号登录站点，再同步个人学习库。',
  ORIGIN:'仅允许本站发起个人学习库同步。',
  OFFLINE:'暂时无法连接共享库，请检查网络后重试。',
  UNAVAILABLE:'共享服务暂不可用，请稍后重试。',
  INVALID:'仅可同步已审核、已核实且不含敏感资料的合成题。',
  INVALID_RESPONSE:'共享库返回的记录校验失败，已停止本次同步。',
  MISSING_RECORD:'共享库中找不到对应版本，请重新核对记录后再同步。',
  TOO_LARGE:'共享内容过大，请选择较短的合成题。'
};
function problem(code,status=0) {
  return Object.assign(new Error(messages[code]), {
    code,status,retryable:code==='OFFLINE' || code==='UNAVAILABLE'
  });
}
function requireValue(ok,code='INVALID') {
  if (!ok) throw problem(code);
}
function fields(obj,keys) {
  requireValue(obj && typeof obj === 'object' && !Array.isArray(obj) &&
    Object.keys(obj).every(k=>keys.includes(k)));
}
function list(value,max,nonempty=false) {
  requireValue(Array.isArray(value) && value.length<=max && (!nonempty || value.length));
  return value;
}

// Reject suspect text on both sides. This is a safety net, not a substitute
// for the user's explicit per-question review of synthetic material.
const restricted = /[<>@{}\[\]\\\x00-\x09\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]|(?:https?|ftp|data|file):|www\.|\d{8}|[a-z0-9_-]{32}|(?:工号|账号|帐号|密码|口令|物料号|物料编码|料号|图纸编号|保密|机密|内部资料|企业内部|作业指导书|生产工单|规则库)|\b(?:password|authorization|bearer|secret|cookie|api[_-]?key|access[_-]?token)\b/i;
function text(value,max=200,empty=false) {
  requireValue(typeof value==='string' && value.length<=max && (empty || value.trim()) &&
    !restricted.test(value.normalize('NFKC')));
}
function count(value) {
  requireValue(Number.isFinite(value) && value>=0 && value<=1e6);
}
function codes(values) {
  for (const code of list(values,32))
    requireValue(typeof code==='string' && /^[A-Z][A-Z0-9_-]{0,7}$/.test(code));
}
const parameters = ['重量档','重量kg','距离档','距离cm','抓取','放置','类型','难搬'];
const status = ['独立','合并','不独立计码','待核实','否定','并行','已确定','默认候选','条件候选','已阻断'];
const eventFields = ['verb','object','hand','tool','origin','target','quote','segmentId',
  'completion','relation','actionConcept','quantity','order'];
const unitFields = ['unitId','codes','acceptableAlternatives','sourceEvidence','segmentIds',
  'standardDescription','actionFamily','parameters','quantity','frequency','parameterSources','status','events'];

function checkUnit(unit,i,segments) {
  fields(unit,unitFields);
  requireValue(unit.unitId==='U'+String(i+1).padStart(2,'0'));
  codes(unit.codes);
  for (const alt of list(unit.acceptableAlternatives ?? [],8)) {
    codes(alt);
    requireValue(alt.length && unit.codes.length);
  }
  for (const key of ['sourceEvidence','standardDescription']) if (key in unit) text(unit[key],512);
  if ('actionFamily' in unit) requireValue(['A','P','H','B','Z','K','VA','PROC',''].includes(unit.actionFamily));
  if ('status' in unit) requireValue(status.includes(unit.status));
  if ('segmentIds' in unit) for (const id of list(unit.segmentIds,32)) requireValue(segments.has(id));
  for (const key of ['quantity','frequency']) if (key in unit) count(unit[key]);
  if ('parameters' in unit) {
    fields(unit.parameters,parameters);
    for (const [k,v] of Object.entries(unit.parameters)) {
      if (k==='难搬') requireValue(typeof v==='boolean');
      else if (['重量kg','距离cm','距离档'].includes(k)) count(v);
      else text(v,48);
    }
  }
  if ('parameterSources' in unit) {
    fields(unit.parameterSources,[...parameters,'数量','频率']);
    for (const v of Object.values(unit.parameterSources)) text(v,80);
  }
  if ('events' in unit) for (const event of list(unit.events,32)) {
    fields(event,eventFields);
    for (const [k,v] of Object.entries(event)) {
      if (k==='quantity') count(v);
      else if (k==='order') requireValue(positive(v));
      else if (k==='segmentId') requireValue(segments.has(v));
      else text(v,k==='quote'?512:120,true);
    }
  }
  requireValue(unit.codes.length || unit.events?.length || unit.status || unit.standardDescription ||
    unit.actionFamily || unit.quantity || unit.frequency || Object.keys(unit.parameters||{}).length);
}

// Only this closed schema crosses the network. Lexical maps, executable
// policies, settings, worksheet rows, historical reviews and logs never do.
function checkPayload(payload) {
  fields(payload,['schema','ruleVersion','ruleHash','question','answer']);
  const {schema,ruleVersion,ruleHash,question:q,answer:a}=payload;
  requireValue(schema===SHARE_SCHEMA && hash(ruleHash));
  text(ruleVersion,64);
  fields(q,['caseId','sourceType','sourceText','scenarioGroup','segments']);
  requireValue(q.caseId==='Q1' && q.sourceType==='synthetic');
  text(q.sourceText,2048);
  text(q.scenarioGroup,64,true);
  const segments = new Set();
  let pos=0;
  for (const s of list(q.segments,32,true)) {
    fields(s,['id','text','hand','groupId','stepId']);
    requireValue(s.id==='s'+(segments.size+1) && ['','左手','右手','双手','两手'].includes(s.hand));
    for (const key of ['groupId','stepId'])
      requireValue(typeof s[key]==='string' && /^(?:\d{1,4}(?:\.\d{1,4}){0,4})?$/.test(s[key]));
    text(s.text,2048);
    const at=q.sourceText.indexOf(s.text,pos);
    requireValue(at>=0);
    pos=at+s.text.length;
    segments.add(s.id);
  }
  fields(a,['caseId','ruleVersion','reviewedByUser','expectedUnits']);
  requireValue(a.caseId==='Q1' && a.ruleVersion===ruleVersion && a.reviewedByUser===true);
  list(a.expectedUnits,32,true).forEach((u,i)=>checkUnit(u,i,segments));
  try { checkPrivacy(payload); } catch { throw problem('INVALID'); }
  requireValue(bytes.encode(JSON.stringify(payload)).length<=24*1024,'TOO_LARGE');
}

// Re-key every reference together. Retain source spans verbatim, including
// punctuation, so a receiving device can repeat alignment and verification.
export function makeShare(batch,entry) {
  const {caseId,question:q,answer:a,judgement,firstPrediction:first}=entry;
  requireValue(trainable(batch,entry) && !batch.ruleConflict && !batch.recheckedFrom &&
    batch.sourceType==='synthetic' && q.sourceType==='synthetic' && !q.station &&
    first.sourceType==='synthetic' && first.sourceText===q.sourceText &&
    first.ruleVersion===batch.ruleVersion && first.ruleHash===batch.ruleHash &&
    !entry.error && !entry.conflict && !judgement.conflict && !judgement.conflicts?.length &&
    [q,a,first,judgement].every(x=>x.caseId===caseId));
  const ids = new Map();
  const segments = list(q.segments,32,true).map((s,i)=>{
    requireValue(!s.station && !s.material && !s.equipment && !s.timestamp &&
      typeof s.id==='string' && s.id && !ids.has(s.id));
    const id='s'+(i+1);
    ids.set(s.id,id);
    return {id,text:s.text,hand:s.hand||'',groupId:s.groupId||'1',stepId:s.stepId||''};
  });
  function ref(id) {
    requireValue(ids.has(id));
    return ids.get(id);
  }
  const expectedUnits = list(a.expectedUnits,32,true).map((unit,i)=>{
    const mapped={...unit,unitId:'U'+String(i+1).padStart(2,'0')};
    delete mapped.reviewNote; // Personal review notes never enter shared examples.
    if (unit.segmentIds) mapped.segmentIds=unit.segmentIds.map(ref);
    if (unit.events) mapped.events=unit.events.map(e=>'segmentId' in e?{...e,segmentId:ref(e.segmentId)}:e);
    return mapped;
  });
  const {ruleVersion,ruleHash}=batch;
  const payload={
    schema:SHARE_SCHEMA,ruleVersion,ruleHash,
    question:{caseId:'Q1',sourceType:'synthetic',sourceText:q.sourceText,scenarioGroup:q.scenarioGroup||'',segments},
    answer:{caseId:'Q1',ruleVersion,reviewedByUser:true,expectedUnits}
  };
  checkPayload(payload);
  return structuredClone(payload);
}

// Case, segment, batch, device, rule and answer IDs must never fork a question.
export async function shareId(question) {
  text(question.sourceText,2048);
  const content=question.sourceText.normalize('NFKC').trim().replace(/\s+/gu,' ');
  return digest(['mtm-share-question/1',content]);
}

// Object order has no meaning for replay detection. Array order is evidence.
export function payloadJSON(value) {
  return JSON.stringify(value,(_,x)=>x && typeof x==='object' && !Array.isArray(x)
    ? Object.fromEntries(Object.keys(x).sort().map(k=>[k,x[k]])) : x);
}

async function checkRecord(record,write) {
  fields(record,write ? ['id','state','payload','baseVersion'] : ['id','state','payload','version','seq','updatedAt']);
  requireValue(hash(record.id) && states.includes(record.state));
  if (write) requireValue(natural(record.baseVersion));
  else requireValue(positive(record.version) && positive(record.seq) && positive(record.updatedAt));
  if (record.state==='active') {
    checkPayload(record.payload);
    requireValue(record.id===await shareId(record.payload.question));
  } else requireValue(record.payload===null);
}
export async function checkRequest(body) {
  fields(body,['cursor','changes','account']);
  const {cursor,changes,account}=body;
  requireValue(natural(cursor) && (hash(account) || (account===null && cursor===0 && !changes?.length)));
  const ids = new Set();
  for (const change of list(changes,MAX_CHANGES)) {
    await checkRecord(change,true);
    requireValue(!ids.has(change.id));
    ids.add(change.id);
  }
}

async function checkPage(page,input) {
  fields(page,['account','cursor','hasMore','records','accepted','conflicts']);
  requireValue(hash(page.account) && (!input.account || input.account===page.account) && typeof page.hasMore==='boolean');
  let cursor=input.cursor;
  for (const row of list(page.records,PAGE_SIZE)) {
    await checkRecord(row,false);
    requireValue(row.seq>cursor);
    cursor=row.seq;
  }
  requireValue(page.cursor===cursor && (!page.hasMore || page.records.length===PAGE_SIZE));
  const pending=new Map(input.changes.map(c=>[c.id,c]));
  for (const key of ['accepted','conflicts']) for (const row of list(page[key],MAX_CHANGES)) {
    await checkRecord(row,false);
    const proposed=pending.get(row.id);
    requireValue(pending.delete(row.id));
    if (key==='accepted') requireValue(proposed.state===row.state && payloadJSON(proposed.payload)===payloadJSON(row.payload));
  }
  requireValue(!pending.size);
}

export async function syncPage({cursor=0,changes=[],account=null,signal,fetcher=globalThis.fetch}={}) {
  const input=structuredClone({cursor,changes,account});
  await checkRequest(input);
  const body=JSON.stringify(input);
  requireValue(bytes.encode(body).length<=MAX_BODY,'TOO_LARGE');
  const guard=new AbortController();
  const abort=()=>guard.abort();
  signal?.throwIfAborted();
  signal?.addEventListener('abort',abort,{once:true});
  const timer=setTimeout(abort,20000);
  let response,data;
  try {
    response=await fetcher('/api/learning-sync',{
      method:'POST',mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store',
      headers:{'Content-Type':'application/json','X-MTM-Sync':SHARE_SCHEMA},
      body,signal:guard.signal
    });
    data=await response.json();
  } catch {
    signal?.throwIfAborted();
    if (!response || guard.signal.aborted) throw problem('OFFLINE');
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort',abort);
  }
  signal?.throwIfAborted();
  if (!response.ok) {
    const fallback=response.status===401?'AUTH_REQUIRED':response.status===403?'ORIGIN':
      response.status>=500 || [408,429].includes(response.status)?'UNAVAILABLE':'INVALID';
    throw problem(typeof data?.code==='string' && Object.hasOwn(messages,data.code)?data.code:fallback,response.status);
  }
  try { await checkPage(data,input); }
  catch { throw problem('INVALID_RESPONSE',response.status); }
  return data;
}
