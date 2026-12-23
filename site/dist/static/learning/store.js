// IndexedDB lives in the existing conversion Worker. Transactions only await
// requests on the transaction itself; inference, parsing and I/O run outside.
import {
  SCHEMA, KINDS, ensure, unique, digest, checkBatch, checkQuestion, checkPrediction,
  checkTrials, checkDetails, checkItem, checkPrivacy, trainable, references, readBackup
} from './backup.js';

const CASE_STORES = ['questions', 'first', 'trials', 'reviews'];
const BATCH = ['batches', ...CASE_STORES];
const LEDGER = ['meta', 'knowledge', 'versions', 'history'];
const ALL = [...BATCH, ...LEDGER, 'logs', 'legacy', 'archives'];
const BLIND = ['batches', 'questions', 'first', 'trials'];
const ID_FIELDS = ['batchId','purpose','sourceType','mode','enhanced','ruleVersion','ruleHash',
  'settingsHash','modelVersion','knowledgeVersion','fingerprint','count','createdAt','imported','deleted','recheckedFrom','retryOf',
  'sharedId','sharedVersion','withdrawnCaseIds'];
const LIVE = 'head';
let opening;

// Keep the identity of an audit entry across browser restarts and backups.
// Parallel tabs can finish operations within the same millisecond.
function audit(t,entry) {
  const logId=crypto.randomUUID();
  t.logs.add({...entry,logId},[entry.time,logId]);
}

function explain(err) {
  switch (err?.name) {
    case 'QuotaExceededError': return new Error('本机存储空间不足。请先备份并释放空间，再恢复任务。');
    case 'SecurityError':
    case 'NotAllowedError': return new Error('浏览器未允许本地数据库，请检查站点存储权限。');
    case 'ConstraintError': return new Error('记录已存在，请刷新后继续。');
    case 'AbortError':
    case 'InvalidStateError':
    case 'UnknownError': return new Error('本机数据库写入中断，未提交的操作已撤销。请检查存储空间并重试。');
    default: return err;
  }
}

function open() {
  return opening ??= new Promise((resolve,reject) => {
    ensure(globalThis.indexedDB, '此浏览器不支持本地学习数据库');
    const req = indexedDB.open('mtm-converter:learning', 2);
    let blocked = false;
    req.onupgradeneeded = event => {
      const d = req.result;
      // Additive upgrade. Ordinary prediction transactions never include
      // draft labels, assessment records or a mutable knowledge workspace.
      d.createObjectStore('autoTasks',{keyPath:'id'}).createIndex('identity','identity',{unique:true});
      d.createObjectStore('autoCases');
      d.createObjectStore('autoAnswers');
      d.createObjectStore('autoPredictions');
      d.createObjectStore('autoKnowledge');
      d.createObjectStore('autoEvents');
      if(event.oldVersion>=1)return;
      d.createObjectStore('meta').put(0,LIVE);
      d.createObjectStore('batches', {keyPath:'batchId'});
      // Deliberately keep answers and reviews out of the blind transactions.
      for (const name of CASE_STORES) {
        const s = d.createObjectStore(name, {keyPath:['batchId','caseId']});
        s.createIndex('batch','batchId');
      }
      d.createObjectStore('knowledge',{keyPath:'id'}).createIndex('version','version');
      d.createObjectStore('history',{keyPath:['version','id']});
      d.createObjectStore('versions',{keyPath:'version'}).add({version:0, time:Date.now(), reason:'初始版本'});
      d.createObjectStore('logs');
      d.createObjectStore('legacy',{keyPath:['kind','id']});
      d.createObjectStore('archives',{keyPath:'id'});
    };
    req.onblocked = () => {
      blocked = true;
      reject(new Error('学习库正在升级，请先关闭本网站的其他标签页。'));
    };
    req.onerror = () => reject(req.error);
    req.onsuccess = () => {
      const db = req.result;
      if (blocked) { db.close(); return; }
      db.onversionchange = db.onclose = () => { db.close(); opening = null; };
      resolve(db);
    };
  }).catch(error => { opening = null; throw explain(error); });
}
function read(req) {
  return new Promise((resolve,reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function transaction(names, mode, work) {
  const db = await open();
  let tx;
  try { tx = db.transaction(names, mode); } catch (error) { throw explain(error); }
  const done = new Promise(resolve => {
    tx.oncomplete = () => resolve(null);
    tx.onabort = () => resolve(tx.error || new DOMException('任务未保存','AbortError'));
  });
  try {
    const result = await work(Object.fromEntries(names.map(n=>[n,tx.objectStore(n)])));
    const failure = await done;
    if (failure) throw failure;
    return result;
  } catch (error) {
    try { tx.abort(); } catch { /* already aborted */ }
    const failure = await done;
    throw explain(failure?.name === 'QuotaExceededError' ? failure : error);
  }
}
const write = (names,work) => transaction(names, 'readwrite', work);
const query = (names,work) => transaction(names, 'readonly', work);
const get = (store,key) => read(store.get(key));
const inBatch = (store,id) => read(store.index('batch').getAll(id));
const visible = b => b && !b.deleted;

export function listBatches() {
  return query(['batches'], async t => (await read(t.batches.getAll()))
    .filter(b=>visible(b) && (!b.autoTask || b.imported)).sort((a,b) => b.updatedAt-a.updatedAt));
}

function combine(q, first, trials, reviews) {
  return {
    ...q.data,
    ...(first && {firstPrediction:first.data}),
    ...(trials && {trials:trials.data}),
    ...reviews?.data
  };
}

async function load(t,batch) {
  const id = batch.batchId;
  const [rows,first,trials,reviews] = await Promise.all(CASE_STORES.map(async name => {
    const records = t[name] ? await inBatch(t[name],id) : [];
    return name === 'questions' ? records.sort((a,b)=>a.pos-b.pos) : new Map(records.map(row=>[row.caseId,row]));
  }));
  const entries = rows.map(q=>combine(q,first.get(q.caseId),trials.get(q.caseId),reviews.get(q.caseId)));
  return {batch,entries};
}

export function loadBatch(batchId,{blind=false}={}) {
  return query(blind ? BLIND : BATCH,async t => {
    const b = await get(t.batches,batchId);
    return visible(b) && (!b.autoTask || b.imported) ? load(t,b) : null;
  });
}

export function loadEntry(batchId,caseId,{blind=false}={}) {
  return query(blind ? BLIND : BATCH,async t => {
    const [b,q,first,trials,reviews] = await Promise.all([
      get(t.batches,batchId), ...CASE_STORES.map(n=>t[n] && get(t[n],[batchId,caseId]))
    ]);
    return visible(b) && q ? combine(q,first,trials,reviews) : null;
  });
}

// Resume reads primary keys only from the prediction store. A long batch need
// not reload any processed action graphs or any grades before continuing.
export function pendingQuestions(batchId) {
  return query(['batches','questions','first'],async t => {
    const [batch,keys,questions] = await Promise.all([
      get(t.batches,batchId), read(t.first.index('batch').getAllKeys(batchId)), inBatch(t.questions,batchId)
    ]);
    if (!visible(batch)) return null;
    const frozen = new Set(keys.map(k=>k[1]));
    const entries = questions.filter(q=>!frozen.has(q.caseId)).sort((a,b)=>a.pos-b.pos).map(q=>q.data);
    return {batch,entries,frozenIds:[...frozen]};
  });
}

async function families(t,purpose) {
  const batches = (await read(t.batches.getAll())).filter(b=>visible(b) && (!purpose || b.purpose === purpose));
  return (await Promise.all(batches.map(async b =>
    (await inBatch(t.questions,b.batchId)).map(({data:{caseId,question:q,family},groupKeys,groupVersion})=>({
      batchId:b.batchId,caseId,family,groupKeys,groupVersion,scenarioGroup:q.scenarioGroup,sourceType:q.sourceType,imported:!!b.imported,
      purpose:b.purpose,sourceText:q.sourceText,withdrawn:!!b.withdrawnCaseIds?.includes(caseId)
    }))
  ))).flat();
}
export const familyIndex = purpose => query(['batches','questions'], t=>families(t,purpose));

// Repeat the train/holdout boundary inside the creation transaction. Otherwise
// simultaneous imports in two tabs could both pass the earlier UI check.
const normalized = s => s.normalize('NFKC').trim().toLowerCase().replace(/[\p{P}\s]/gu,'');
function guardSplit(purpose, entries, existing) {
  const rows = existing.filter(x=>x.purpose!==purpose);
  if (!rows.length) return;
  const text = new Set(rows.map(x=>normalized(x.sourceText)));
  const families = new Set(rows.map(x=>x.family));
  const groups = new Set(rows.map(x=>normalized(x.scenarioGroup||'')).filter(Boolean));
  for (const {caseId,family,question:q} of entries) {
    ensure(!families.has(family) && !groups.has(normalized(q.scenarioGroup||'')) && !text.has(normalized(q.sourceText)),
      '题目 ' + caseId + ' 与另一用途的题目或场景重合，请分开学习和独立评估。');
  }
}

function install(t,batch,entries,lineage) {
  const {batchId} = batch;
  t.batches.add(batch);
  entries.forEach(({caseId,question,family,firstPrediction,trials,error,...details},pos)=>{
    const make = data=>({batchId,caseId,data});
    t.questions.add({...make({caseId,question,family,...(error!=null && {error})}),pos,...lineage?.[pos]});
    if (firstPrediction) t.first.add(make(firstPrediction));
    if (trials) t.trials.add(make(trials));
    if (Object.keys(details).length) t.reviews.add(make(details));
  });
}

export async function createBatch(input,entries) {
  const now = Date.now();
  const batch = {...input,createdAt:now,updatedAt:now,rev:1,frozenCount:0,phase:'ready'};
  const {batchId} = batch;
  checkBatch(batch);
  ensure(!batch.imported && !batch.deleted && entries.length===batch.count,'批次题量不符');
  unique(entries,x=>x.caseId,'测试题');
  for (const e of entries) {
    ensure(Object.keys(e).every(k=>['caseId','question','family'].includes(k)),'题目导入不得包含答案或预测');
    checkQuestion(batch,e);
  }
  checkPrivacy({batch,entries});
  return write([...BLIND,'logs'],async t=>{
    const old = await get(t.batches,batchId);
    if (old) {
      ensure(!old.deleted && !old.autoTask && !old.imported && !old.sharedId && old.fingerprint===batch.fingerprint
        && old.purpose===batch.purpose && old.count===batch.count
        && (old.recheckedFrom||'')===(batch.recheckedFrom||'') && (old.retryOf||'')===(batch.retryOf||''),'批次 ID 已占用，请修改批次编号。');
      return load(t,old);
    }
    guardSplit(batch.purpose,entries,await families(t,batch.purpose==='eval'?'learn':'eval'));
    install(t,batch,entries);
    audit(t,{batchId,time:now,stage:'导入',count:entries.length});
    return {batch,entries};
  });
}

const locked = new Set(ID_FIELDS);
function mergeTrials(batch, q, prior, next) {
  checkTrials(batch,q,next);
  ensure(next.length>=prior.length,'不能删除已有试验');
  prior.forEach((before,i)=>{
    const after = next[i];
    ensure(before.runId===after.runId && ['off','on'].every(key=>!before[key]
      || JSON.stringify(before[key])===JSON.stringify(after[key])), '不能覆盖已有对照试验');
  });
}

async function changeCase(t,b,change) {
  const {caseId, firstPrediction, trials, error, ...details} = change;
  const key = [b.batchId,caseId];
  const q = await get(t.questions,key);
  ensure(q && !['question','family','batchId'].some(k=>Object.hasOwn(change,k)), '题目不存在或试图修改原题');
  const make = data=>({batchId:b.batchId,caseId,data});
  if (Object.hasOwn(change,'error')) {
    ensure(error==null || typeof error==='string','异常记录格式无效');
    q.data.error=error;
    t.questions.put(q);
  }
  if (Object.hasOwn(change,'firstPrediction')) {
    checkPrediction(b,q.data.question,firstPrediction);
    ensure(!await read(t.first.getKey(key)), '首次预测已经冻结，不能覆盖。');
    t.first.add(make(firstPrediction));
    b.frozenCount++;
  }
  if (Object.hasOwn(change,'trials')) {
    const prior = await get(t.trials,key);
    mergeTrials(b,q.data.question,prior?.data||[],trials);
    t.trials.put(make(trials));
  }
  if (!Object.keys(details).length) return;
  const old = (await get(t.reviews,key))?.data;
  if (old?.answer && Object.hasOwn(details,'answer')) {
    ensure(JSON.stringify(old.answer)===JSON.stringify(details.answer),'已有审核答案不能被覆盖');
  }
  const updated = {...old,...details};
  // A deferred placeholder for a missing label is not a review of a later
  // supplement. Keep the frozen prediction and recompute its derivative only.
  if (details.answer && !old?.answer && details.judgement===null) delete updated.learning;
  else if (old?.judgement && Object.hasOwn(details,'judgement')) {
    ensure(JSON.stringify(old.judgement)===JSON.stringify(details.judgement),'已有判题记录不能被覆盖');
  }
  const pairs = updated.evaluations && (await get(t.trials,key))?.data;
  checkDetails(b,caseId,updated,pairs);
  t.reviews.put(make(updated));
}

export const headVersion = () => query(['meta'], t=>get(t.meta,LIVE));
export function catalogue(since=-1,{indexOnly=false}={}) {
  const stores = indexOnly ? ['meta','knowledge'] : ['meta','knowledge','versions','archives','batches'];
  return query(stores,async t=>{
    const version = await get(t.meta,LIVE);
    const reset = since < 0 || since > version;
    const items = reset ? await read(t.knowledge.getAll()) : since===version ? []
      : await read(t.knowledge.index('version').getAll(IDBKeyRange.lowerBound(since,true)));
    if (indexOnly) return {version,items,reset};
    const versions = (await read(t.versions.getAll())).reverse();
    const active = new Set((await read(t.batches.getAll())).filter(visible).map(b=>b.batchId));
    const archived = (await read(t.archives.getAll())).flatMap(a=>a.knowledge.filter(
      k=>references(k).every(s=>active.has(s.batchId))
    ).map(k=>({
      ...k, imported:true, status:'quarantine', disabledReason:'备份仅供核对，未加入推理'
    })));
    return {version,items,reset,versions,archived};
  });
}

function commitVersion(t,current,items,reason,batchId='') {
  if (!items.length) return current;
  const version = current+1, time = Date.now();
  for (const item of items) {
    const changed = {...item,version,createdAt:item.createdAt||time,updatedAt:time};
    t.knowledge.put(changed);
    t.history.add(changed);
  }
  const record = {version,time,reason,batchId,count:items.length};
  t.versions.add(record);
  audit(t,{...record,stage:'知识'});
  t.meta.put(version,LIVE);
  return version;
}

// Validate a new source once per commit. Old sources were verified when
// admitted, and deleting a source revokes all dependent items in one write.
async function validateAdmissions(t,batch,changes) {
  ensure(batch.purpose==='learn','独立评估不允许提交学习知识');
  unique(changes,item=>item.id,'知识');
  const ready = [];
  const checked = new Map();
  const sourceKey = ref=>JSON.stringify([ref.batchId,ref.caseId,ref.family,ref.scenarioGroup,ref.unitId,ref.approval]);
  for (const item of changes) {
    checkItem(item);
    const previous = await get(t.knowledge,item.id);
    if (previous) {
      ensure(previous.kind===item.kind && previous.ruleHash===item.ruleHash && previous.sourceType===item.sourceType,
        '同名知识版本冲突，请重新核实');
      ensure(previous.disabledReason==='来源已撤回' || !['disabled','quarantine'].includes(previous.status) || ['disabled','quarantine'].includes(item.status),
        '已停用或隔离的知识不能自动重新启用');
    }
    const refs = references(item);
    ensure(refs.some(ref=>ref.batchId===batch.batchId), '知识缺少本批次来源');
    ensure(item.ruleHash===batch.ruleHash && item.ruleVersion===batch.ruleVersion,
      '知识规则已变更，请使用当前规则重新核实');
    const old = new Set(previous?.sources.map(sourceKey));
    for (const [i,ref] of refs.entries()) {
      const counter = i >= item.sources.length;
      const key = sourceKey(ref);
      if (!counter && old.has(key) && previous.level===item.level && previous.status===item.status) continue;
      if (!checked.has(key)) {
        const pair = [ref.batchId,ref.caseId];
        const [owner,q,r] = await Promise.all([
          get(t.batches,ref.batchId),get(t.questions,pair),get(t.reviews,pair)
        ]);
        ensure(visible(owner) && !owner.imported && owner.purpose==='learn' && !owner.withdrawnCaseIds?.includes(ref.caseId) && q && r
          && owner.ruleHash===batch.ruleHash && q.data.family===ref.family
          && (q.data.question.scenarioGroup||'')===(ref.scenarioGroup||'')
          && r.data.answer?.reviewedByUser, '知识来源不完整或未经审核');
        const unit=r.data.judgement?.units?.find(u=>u.unitId===ref.unitId);
        checked.set(key,{type:q.data.question.sourceType,validation:r.data.judgement?.validation,unit});
      }
      const source = checked.get(key);
      ensure(counter ? (!ref.sourceType || ref.sourceType===source.type) : source.type===item.sourceType,
        '知识来源不能混用合成与生产数据');
      ensure(ref.unitId ? source.unit?.eligible && (item.status!=='active'||source.unit.replay==='通过') :
        source.validation==='verified' || item.status!=='active' && source.validation==='reference',
        '未核实的来源无法支持这条知识');
    }
    const same = previous && JSON.stringify({...previous,version:null,updatedAt:null})===
      JSON.stringify({...item,version:null,updatedAt:null});
    if (!same) ready.push(item);
  }
  return ready;
}

export async function saveBatch(batchId,rev,patch={},changes=[],knowledgeChanges=[],log=null,expectedVersion) {
  unique(changes,c=>c.caseId,'更新题目');
  checkPrivacy({patch,changes,knowledgeChanges,log});
  const reviews = changes.some(c=>Object.keys(c).some(k=>!['caseId','firstPrediction','error','trials'].includes(k)));
  const revealed = reviews || changes.some(c=>c.trials!=null);
  const writesKnowledge = knowledgeChanges.length>0;
  const stores = writesKnowledge ? [...BATCH,...LEDGER,'logs'] : [...(reviews?BATCH:BLIND),'meta','logs'];
  return write(stores,async t=>{
    const [b,version] = await Promise.all([get(t.batches,batchId),get(t.meta,LIVE)]);
    ensure(visible(b) && !b.autoTask && !b.imported && !b.sharedId,'批次已删除、来自共享复核或是只读备份');
    ensure(b.rev===rev,'其他页面已更新本批次，请重新打开后继续。');
    ensure(expectedVersion==null || expectedVersion===version,'知识版本已变化，请重新打开批次。');
    ensure(!writesKnowledge || (expectedVersion===version && b.purpose==='learn'),'提交知识时必须核对用途与版本');
    ensure(!(revealed || writesKnowledge) || b.frozenCount===b.count,'全部首答冻结后才能导入答案或记录评估');
    for (const k of Object.keys(patch)) {
      ensure(!locked.has(k) || b[k]===patch[k],'不能更改批次身份或推理配置');
    }
    await Promise.all(changes.map(change=>changeCase(t,b,change)));
    const updated = {...b,...patch,rev:rev+1,frozenCount:b.frozenCount,updatedAt:Date.now()};
    checkBatch(updated);
    ensure(updated.frozenCount===b.count || ['ready','testing','paused'].includes(updated.phase),
      '还有未完成的首次作答，请继续测试。');
    if (writesKnowledge) {
      const accepted = await validateAdmissions(t,b,knowledgeChanges);
      const receipt=[];
      for(const k of accepted){
        const before=await get(t.knowledge,k.id);
        const existed=before&&before.disabledReason!=='来源已撤回';
        receipt.push({id:k.id,version:version+1,status:k.status,level:k.level,
          transition:!existed?'new':before.status!=='active'&&k.status==='active'?'activated':'support'});
      }
      commitVersion(t,version,accepted,'批次学习',batchId);
      for(const change of changes.filter(x=>x.learning)){
        const row=await get(t.reviews,[batchId,change.caseId]);
        const learn=row.data.learning;
        learn.receipts=[...(learn.receipts||[]),...receipt];
        for(const u of row.data.judgement.units||[]){
          const owned=accepted.filter(k=>k.sources.some(s=>s.batchId===batchId&&s.caseId===change.caseId&&s.unitId===u.unitId));
          u.knowledgeIds=[...new Set([...u.knowledgeIds,...owned.map(k=>k.id)])];
          u.written=u.knowledgeIds.length>0;
          u.effective=owned.some(k=>k.status==='active');
        }
        t.reviews.put(row);
      }
    }
    if (log) audit(t,{...log,batchId,time:updated.updatedAt,rev:updated.rev});
    t.batches.put(updated);
    return updated;
  });
}

// Retain corroborating sources. A tombstone keeps its last source only for
// history / backup compatibility. It cannot be retrieved or cast a vote.
export function subtract(item,withdraw) {
  const sources=item.sources.filter(r=>!withdraw(r));
  const counterexamples=(item.counterexamples||[]).filter(r=>!withdraw(r));
  if(!sources.length)return {...item,status:'disabled',supportCount:0,counterexamples,
    disabledReason:item.disabledReason==='手动停用'?'手动停用':'来源已撤回'};
  const families=new Set(),groups=new Set();
  let supportCount=0;
  for(const s of sources){
    const group=s.scenarioGroup.trim().toLowerCase();
    if(!families.has(s.family)&&(!group||!groups.has(group)))supportCount++;
    families.add(s.family);
    if(group)groups.add(group);
  }
  const next={...item,sources,supportCount,counterexamples};
  const proof=sources.find(r=>r.proof?.strong)?.proof||sources[0].proof;
  if(proof?.evidence)next.evidence=((['pickup','destination'].includes(item.guard)&&proof.lexicalEvidence)||proof.evidence).slice(0,320);
  if(item.level==='L2' && item.status==='active'){
    if(supportCount<2)Object.assign(next,{status:'candidate',grounding:'proposed',reason:'独立支持不足，已停止推广'});
    else if(item.grounding==='structural' && !proof?.strong)next.grounding='supported';
  }
  if(item.level==='L3'&&supportCount<2)next.reason='支持不足，暂不提出规则变更建议';
  return next;
}

export function reviseReviews(batch,patches,expected,stage) {
  unique(patches,c=>c.caseId,'重新审核');
  checkPrivacy(patches);
  const batchId=batch.batchId;
  return write([...BATCH,...LEDGER,'logs'],async t=>{
    const b=await get(t.batches,batchId);
    ensure(visible(b)&&!b.autoTask&&b.rev===batch.rev&&!b.imported&&!b.sharedId&&b.phase==='done'&&
      b.count===b.frozenCount&&expected===await get(t.meta,LIVE),'批次或知识版本已变化，请重新打开。');
    const time=Date.now(), affected=new Set(), revisions={...b.revisedCases};
    for(const {caseId,answer} of patches){
      const key=[batchId,caseId];
      const prior=(await get(t.reviews,key))?.data;
      ensure(prior&&await read(t.first.getKey(key))&&!b.withdrawnCaseIds?.includes(caseId),'缺少可复用的首次作答或来源已撤回。');
      ensure(!answer||answer.reviewedByUser===true&&answer.ruleVersion===b.ruleVersion,'审核确认或版本不匹配。');
      const {history=[],...record}=prior;
      const next={answer,judgement:null,history:[...history,{...record,time}]};
      checkDetails(b,caseId,next);
      t.reviews.put({batchId,caseId,data:next});
      affected.add(caseId);
    }
    const drop=r=>r.batchId===batchId&&affected.has(r.caseId);
    const changes=b.purpose==='learn'?(await read(t.knowledge.getAll()))
      .filter(k=>references(k).some(drop)).map(k=>subtract(k,drop)):[];
    const version=commitVersion(t,expected,changes,stage,batchId);
    for(const id of affected)revisions['#'+id]=version;
    const updated={...b,revisedCases:revisions,phase:'grading',rejudging:true,cancelled:false,
      comparison:null,latestCompare:null,pausedFrom:'',updatedAt:time,rev:b.rev+1};
    checkBatch(updated);
    t.batches.put(updated);
    audit(t,{batchId,time,stage,version,count:patches.length});
    return updated;
  });
}

export function disableKnowledge(id) {
  return write([...LEDGER,'logs'],async t=>{
    const [item,version] = await Promise.all([get(t.knowledge,id),get(t.meta,LIVE)]);
    ensure(item,'此知识不存在或仅为只读备份');
    ensure(item.status!=='quarantine','该条知识已隔离');
    if (item.status==='disabled') return version;
    return commitVersion(t,version,[{...item,status:'disabled',disabledReason:'手动停用'}],'手动停用');
  });
}

// The durable receipt and its one-question batch are committed together.
// A replay after losing a tab or the network never creates a second vote.
const receiptKey=id=>'share/1/'+id;
export const sharedHead=id=>query(['meta'],t=>get(t.meta,receiptKey(id)));
export const sourceKey=({batchId,caseId})=>JSON.stringify([batchId,caseId]);

export async function commitShared({head,prior,guards,retired,version,batch,entry,items=[]}) {
  const {id,state,sources}=head;
  const dropping=new Set(retired.map(sourceKey));
  const keeping=new Set(sources.map(sourceKey));
  checkPrivacy({head,batch,entry,items});
  if(batch){
    checkBatch(batch);
    ensure(state==='active' && batch.sharedId===id && batch.sharedVersion===head.version &&
      batch.count===1 && batch.frozenCount===1 && batch.sourceType==='synthetic' &&
      batch.purpose==='learn' && batch.mode==='local' && !batch.imported && !batch.enhanced &&
      batch.phase==='done' && entry.caseId==='Q1' && entry.judgement.validation==='verified',
      '共享题目未通过本机复核。');
    checkQuestion(batch,entry);
    checkPrediction(batch,entry.question,entry.firstPrediction);
    checkDetails(batch,entry.caseId,entry);
  }
  return write([...BATCH,...LEDGER,'logs'],async t=>{
    const receipt=await get(t.meta,receiptKey(id));
    ensure(receipt?.rev===prior?.rev,'其他页面已更新共享记录，请重新同步。');
    ensure(await get(t.meta,LIVE)===version,'知识版本已变更，请重新同步。');
    const owners=new Map();
    for(const [batchId,rev] of guards){
      const b=await get(t.batches,batchId);
      ensure(visible(b) && !b.autoTask && !b.imported && b.purpose==='learn' && b.rev===rev,
        '共享来源已变更，请重新同步。');
      owners.set(batchId,b);
    }
    if(batch){
      ensure(!await get(t.batches,batch.batchId),'共享批次编号已占用，不能覆盖原始记录。');
      guardSplit('learn',[entry],await families(t,'eval'));
      install(t,batch,[entry]);
    }
    const now=Date.now();
    let withdrawn=false;
    for(const owner of owners.values()){
      const blocked=new Set(owner.withdrawnCaseIds);
      const oldSize=blocked.size;
      for(const ref of retired)if(ref.batchId===owner.batchId)blocked.add(ref.caseId);
      if(blocked.size===oldSize)continue;
      withdrawn=true;
      t.batches.put({...owner,withdrawnCaseIds:[...blocked],updatedAt:now,rev:owner.rev+1});
    }
    const reason=state==='active'?'共享来源已更新':state==='deleted'?'共享记录已删除':'共享记录已停用';
    const patch=new Map();
    const affected=new Set();
    if(dropping.size || !batch && keeping.size){
      for(const item of await read(t.knowledge.getAll())){
        const refs=references(item);
        if(refs.some(ref=>dropping.has(sourceKey(ref)))){
          patch.set(item.id,subtract(item,ref=>dropping.has(sourceKey(ref))));
          if(state!=='active')affected.add(item.id);
        }
        if(state==='active' && !batch && refs.some(ref=>keeping.has(sourceKey(ref))))affected.add(item.id);
      }
    }
    if(batch){
      ensure(items.every(k=>references(k).every(r=>!dropping.has(sourceKey(r)))),
        '新知识仍引用已撤回的题目，已停止写入。');
      for(const item of await validateAdmissions(t,batch,items)){
        patch.set(item.id,item);
        affected.add(item.id);
      }
    }
    const next=commitVersion(t,version,[...patch.values()],batch?'共享题目本机复核':reason,batch?.batchId);
    const knowledgeIds=[...affected];
    const changed=!!batch || withdrawn || next!==version;
    t.meta.put({...head,knowledgeIds,rev:(prior?.rev||0)+1},receiptKey(id));
    if(changed)audit(t,{time:now,stage:batch?'共享复核':reason,batchId:batch?.batchId||'',
      version:next,sharedId:id,sharedVersion:head.version,count:knowledgeIds.length});
    return {sources,knowledgeIds,changed,...(head.note && {note:head.note})};
  });
}

export function deleteBatch(batchId) {
  return write([...LEDGER,'batches','logs'], async t=>{
    const b = await get(t.batches,batchId);
    ensure(visible(b) && (!b.autoTask || b.imported),'请在对应任务中撤回自动学习批次。');
    const time = Date.now();
    t.batches.put({...b,rev:b.rev+1,deleted:true,deletedAt:time,updatedAt:time});
    audit(t,{batchId,time,stage:'删除批次'});
    if (b.purpose==='learn' && !b.imported) {
      const affected = (await read(t.knowledge.getAll()))
        .filter(k=>references(k).some(s=>s.batchId===batchId))
        .map(k=>subtract(k,r=>r.batchId===batchId));
      commitVersion(t,await get(t.meta,LIVE),affected,'删除批次并重算独立支持',batchId);
    }
  });
}

// Only a user-requested rollback reads historical knowledge. Record the result
// as a new revision so other tabs can discard any obsolete index entries.
export function rollback(target) {
  return write([...LEDGER,'batches','logs'],async t=>{
    const current = await get(t.meta,LIVE);
    ensure(Number.isSafeInteger(target) && target>=0 && target<=current
      && await get(t.versions,target),'找不到该知识版本');
    if (target===current) return current;
    const [items,history,batches] = await Promise.all([
      read(t.knowledge.getAll()), read(t.history.getAll(IDBKeyRange.upperBound([target+1],true))),
      read(t.batches.getAll())
    ]);
    const sources = new Map(batches.filter(b=>visible(b) && !b.imported && b.purpose==='learn').map(b=>[b.batchId,b]));
    const snapshot = new Map(history.map(k=>[k.id,k]));
    const patch = [];
    for (const item of items) {
      // A trusted rollback cannot undo deletion or erase a subsequent counterexample.
      if (item.status==='quarantine') continue;
      const prior = snapshot.get(item.id);
      if (prior && prior.version===item.version) continue;
      if (!prior) patch.push({...item,status:'disabled',disabledReason:'目标版本尚无此知识'});
      else {
        const revoked=ref=>!sources.has(ref.batchId)||sources.get(ref.batchId).withdrawnCaseIds?.includes(ref.caseId)
          || (sources.get(ref.batchId).revisedCases?.['#'+ref.caseId]||0)>prior.version;
        patch.push(references(prior).some(revoked)?subtract(prior,revoked):prior);
      }
    }
    return commitVersion(t,current,patch,'回滚至版本 '+target);
  });
}

function legacyRows({examples=[],feedback=[]}) {
  const rows = [];
  for (const [kind,items] of Object.entries({examples,feedback})) {
    ensure(Array.isArray(items),'旧版记录格式无效');
    for (const value of items) {
      ensure(value && typeof value==='object' && !Array.isArray(value),'旧版记录格式无效');
      const id = kind==='examples' ? value.approval || value.caseId : value.id;
      rows.push({kind,id:String(id || JSON.stringify(value)),value});
    }
  }
  return rows;
}
export function migrate(data) {
  const rows = legacyRows(data);
  if (!rows.length) return Promise.resolve({added:0});
  checkPrivacy(rows);
  return write(['legacy'], async t=>{
    // The legacy UI retains control of current records. The migration is only
    // an idempotent archive of each original review, never a promotion.
    let added=0;
    const existing = new Set((await read(t.legacy.getAllKeys())).map(key=>JSON.stringify(key)));
    for (const row of rows) {
      const key=JSON.stringify([row.kind,row.id]);
      if (existing.has(key)) continue;
      existing.add(key);
      t.legacy.add(row);
      added++;
    }
    return {added};
  });
}
async function oldRecords(t) {
  const group={examples:[],feedback:[]};
  for (const {kind,value} of await read(t.legacy.getAll())) group[kind].push(value);
  return group;
}
export const legacy = () => query(['legacy'],oldRecords);

async function collect(t,kind) {
  const out = [];
  const batches = (await read(t.batches.getAll())).sort((a,b)=>a.createdAt-b.createdAt);
  for (const b of batches) {
    if (kind!=='all' && (b.deleted || b.purpose!==(kind==='evaluation'?'eval':'learn'))) continue;
    if (kind==='training' && b.imported) continue;
    const data = await load(t,b);
    if (kind==='training') {
      data.entries = data.entries.filter(e=>!b.withdrawnCaseIds?.includes(e.caseId) && trainable(b,e))
        .map(({history,...e})=>e);
      if (!data.entries.length) continue;
      data.batch = {...b,count:data.entries.length,frozenCount:data.entries.length};
    }
    if (kind==='tests') {
      data.entries = data.entries.map(({learning,history,...entry})=>entry);
    }
    out.push(data);
  }
  return out;
}
export async function trainingEntries() {
  const batches = await query(BATCH,t=>collect(t,'training'));
  const rows = batches.flatMap(({batch,entries})=>entries.map(e=>({...e,batchId:batch.batchId})));
  checkPrivacy(rows);
  return rows;
}

export async function backup(kind='all') {
  ensure(KINDS.includes(kind),'不支持该备份类型');
  const payload = await query(ALL,async t=>{
    const batches = await collect(t,kind);
    const data = {
      schema:SCHEMA,kind,exportedAt:Date.now(),version:await get(t.meta,LIVE),batches,
      knowledge:[],history:[],versions:[],logs:[],legacy:{examples:[],feedback:[]},archives:[]
    };
    if (kind==='all') {
      for (const key of ['knowledge','history','versions','logs','archives']) data[key]=await read(t[key].getAll());
      data.legacy = await oldRecords(t);
    } else if (kind==='training') {
      const admitted = new Map(batches.map(({batch,entries})=>[batch.batchId,new Set(entries.map(e=>e.caseId))]));
      data.knowledge = (await read(t.knowledge.getAll())).filter(k=>k.status==='active'
        && references(k).every(ref=>admitted.get(ref.batchId)?.has(ref.caseId)));
    }
    return data;
  });
  checkPrivacy(payload);
  return {...payload,checksum:await digest(payload)};
}

export async function restore(input,ruleVersion,ruleHash) {
  const data = await readBackup(input);
  const old = legacyRows(data.legacy);
  const provenance = {
    version:data.version,knowledge:data.knowledge,history:data.history,versions:data.versions,logs:data.logs
  };
  const id = await digest(provenance);
  return write([...BATCH,'archives','logs','legacy'],async t=>{
    const existing = await families(t);
    let added=0,skipped=0,quarantined=0,conflicts=0;
    const excluded = new Set();
    for (const {batch:b,entries} of data.batches) {
      const prior = await get(t.batches,b.batchId);
      // Re-import is additive only. A tombstone prevents resurrection.
      if (prior || b.deleted) {
        excluded.add(b.batchId);
        if (prior?.fingerprint!==b.fingerprint || prior?.deleted || b.deleted) conflicts++;
        skipped++;
        continue;
      }
      guardSplit(b.purpose,entries,existing);
      const conflict = b.ruleVersion!==ruleVersion || b.ruleHash!==ruleHash;
      if (conflict) conflicts++;
      const batch = {...b,imported:true,ruleConflict:conflict,archiveId:id,importedAt:Date.now(),
        rev:1,frozenCount:entries.filter(e=>e.firstPrediction).length};
      install(t,batch,entries);
      for (const {caseId,family,question:q} of entries) existing.push({
        batchId:b.batchId,caseId,family,scenarioGroup:q.scenarioGroup,sourceText:q.sourceText,purpose:b.purpose
      });
      added++;
    }
    // A collided or deleted batch must never become the apparent source of
    // somebody else's historical evidence. Keep unrelated imports intact.
    const retained = item => references(item).every(ref=>!excluded.has(ref.batchId));
    if (added) for (const snapshot of [{...provenance,id},...data.archives]) {
      if (await read(t.archives.getKey(snapshot.id))) continue;
      const knowledge=snapshot.knowledge.filter(retained);
      const history=snapshot.history.filter(retained);
      const logs=snapshot.logs.filter(log=>!excluded.has(log.batchId));
      t.archives.add({...snapshot,knowledge,history,logs});
      quarantined+=knowledge.length;
    }
    for (const row of old) {
      if (!await read(t.legacy.getKey([row.kind,row.id]))) t.legacy.add(row);
    }
    if (added || quarantined) audit(t,{stage:'恢复备份',time:Date.now(),archiveId:id,added,skipped,conflicts});
    return {added,skipped,quarantined,conflicts};
  });
}

// Device-local, bounded, separate from training versions. No source text.
export function trackUsage(hits,run){
  const time=Date.now();
  return write(['meta'],async t=>{
    for(const {id,version,stage,segmentIds,used,reason,semanticChange,boundaryEffect,codeEffect,modelEffect,conflicts} of hits){
      const key='usage/'+id, list=await get(t.meta,key)||[];
      list.unshift({run,time,version,stage,segmentIds,used,reason,semanticChange,boundaryEffect,codeEffect,modelEffect,conflicts});
      t.meta.put(list.slice(0,20),key);
    }
  });
}
export function usageOf(ids){
  return query(['meta'],t=>Promise.all(ids.map(id=>get(t.meta,'usage/'+id))));
}

// The automatic queue must share the same IDB transaction as the existing
// ledger for publication and source withdrawal. Do not expose it to RPC.
export const queueDB={read,get,query,write,install,audit,validateAdmissions,
  commitVersion,guardSplit,families,BATCH,LEDGER,LIVE};
