// V2 human corrections. Keep an independent ledger so opening this site with an
// earlier worker never downgrades or clears its learning database.
import { $, state, escape as h, saveBlob, icon, api } from './common.js';

const SCHEMA='mtm-converter/corrections/2';
const kinds={edit:'字段纠正',confirm:'人工确认',delete:'排除错误动作',insert:'补充遗漏动作',
  split:'动作拆分',merge:'动作合并',move:'顺序调整',boundary:'边界调整'};
const names={verb:'动词',object:'操作对象',tool:'工具',origin:'来源',target:'目标',hand:'手别',
  actionFamily:'工序类别',standardDescription:'标准描述',quantity:'数量',frequency:'频率',
  mtmCode:'MTM 代码',noCount:'不独立计码',heldConfirmed:'持有状态',station:'工站',groupId:'大步骤'};
const factors=['重量kg','重量档','难搬','抓取','放置','距离cm','距离档','类型'];
const fields=[...Object.keys(names),...factors];
const structural=k=>!['edit','confirm'].includes(k);
const session=new Set();
const station=()=>String(state.lastInput?.station||$('station')?.value||'').trim();
const norm=x=>String(x??'').normalize('NFKC').trim().replace(/\s+/g,' ').toLowerCase();
const key=JSON.stringify;
const unique=a=>[...new Set(a)];
const byTime=(a,b)=>a.createdAt-b.createdAt || a.id.localeCompare(b.id);
const source=r=>String(r?.input?.sourceText||r?.sourceText||r?.standardDescription||'');
const textOf=r=>norm(source(r));
const required=(b,msg='纠正备份的数据结构无效，未写入任何记录。')=>{if(!b)throw Error(msg)};
let opening;

function open(){
  return opening??=new Promise((resolve,reject)=>{
    required(globalThis.indexedDB,'浏览器不支持本机知识库。');
    const r=indexedDB.open('mtm-converter:corrections',1);
    let blocked=false;
    r.onupgradeneeded=()=>{
      const s=r.result.createObjectStore('journal',{keyPath:'id'});
      s.createIndex('lookup','keys',{multiEntry:true});
      s.createIndex('scene','scene');
      s.createIndex('created','createdAt');
    };
    r.onblocked=()=>{blocked=true;reject(Error('请关闭正在使用纠正库的旧页面后重试。'))};
    r.onerror=()=>reject(r.error);
    r.onsuccess=()=>{
      const db=r.result;
      if(blocked){db.close();return}
      db.onversionchange=db.onclose=()=>{opening=null;db.close()};
      resolve(db);
    };
  }).catch(error=>{opening=null;throw error});
}
function read(request){
  return new Promise((resolve,reject)=>{
    request.onsuccess=()=>resolve(request.result);
    request.onerror=()=>reject(request.error);
  });
}
// Only IDB requests inside work(). Resolve edits after commit, including quota checks.
async function transaction(mode,work){
  const db=await open();
  const tx=db.transaction('journal',mode);
  const done=new Promise(resolve=>{
    tx.oncomplete=()=>resolve(null);
    tx.onabort=()=>resolve(tx.error||Error('本机纠正库事务中断。'));
  });
  try{
    const value=await work(tx.objectStore('journal'));
    const err=await done;
    if(err)throw err;
    return value;
  }catch(err){
    try{tx.abort()}catch{}
    const failure=await done;
    if([err?.name,failure?.name].includes('QuotaExceededError'))
      throw Error('本机存储空间不足。请备份后释放空间，再重新保存。');
    throw err;
  }
}
const write=work=>transaction('readwrite',work);
const query=work=>transaction('readonly',work);
const all=()=>query(s=>read(s.index('created').getAll()));
const get=(s,id)=>read(s.get(id));

function values(row){
  const i=row.input||{};
  return Object.fromEntries(fields.map(k=>[k,factors.includes(k)?i.parameters?.[k]??null:i[k]??null]));
}
function positions(r){
  return (r.input?.spans?.length?r.input.spans:r.originalEvidence?.length?r.originalEvidence:r.trace?.events||[]).map(
    ({segmentId,start,end,line,quote})=>({segmentId,start,end,line,quote}));
}
function snapshot(r){
  const i=r.input||{};
  return {sourceText:source(r),standardDescription:r.standardDescription,step:r.stepId,
    boundary:i.boundary||'',segmentIds:i.segmentIds||[],fragments:i.fragments||[],positions:positions(r),
    values:values(r),quantity:r.quantity,frequency:r.frequency,actionFamily:r.actionFamily,
    parameters:r.parameters||{},parameterSources:r.parameterSources||{},code:r.code||r.candidateCode||'',
    noCount:!!i.noCount,manualFields:i.manualFields||[],linkedFields:i.linkedFields||[],
    context:features(r),parallelGroup:i.parallelGroup||'',timestamp:i.timestamp||'',evidence:i.evidence||''};
}
function hint(r,kind){
  return (r.bpsHits||[]).filter(x=>x.kind===kind).sort((a,b)=>b.word.length-a.word.length)[0];
}
// Matching features refer to the evidence BEFORE a human patch, even if the
// object or tool was subsequently edited. Never index a prediction as a vote.
export function features(r){
  if(r.correctionAnchor)return r.correctionAnchor;
  if(r.memory?.anchor)return r.memory.anchor;
  const i=r.input||{},e=r.industrial?.[0]||{},s=r.semantics||{};
  const noun=hint(r,'noun'),v=hint(r,'verb'),t=hint(r,'tool');
  const raw=textOf(r);
  const word=norm(i.verb||e.originalVerb||v?.word);
  const object=norm(i.object||e.objectName||e.object||noun?.word);
  return {text:raw,verb:word,concept:norm(e.actionConcept||v?.concepts?.[0]||word),object,
    category:norm(i.objectCategory||e.objectCategory||noun?.group||object),
    tool:norm(i.tool||e.tool||t?.word),material:norm(r.material||i.material||e.material||object),
    equipment:norm(r.equipment||i.equipment||e.equipment),station:norm(i.station||r.station||station()),
    origin:norm(i.origin||e.origin),target:norm(i.target||e.target),hand:norm(i.hand||r.hand),
    direction:norm(s.direction||i.direction),purpose:norm(i.purpose||e.purpose||e.actionConcept||word),
    control:norm(i.controlState||e.controlState||e.stateBefore?.control||e.stateBefore?.held||
      (typeof e.stateBefore==='string'?e.stateBefore:'')||s.controlState||i.heldConfirmed||''),
    relation:norm(s.relation||i.relation),completion:norm(s.completion||i.completion),
    negative:i.evidence==='negated'||/(?:不再|无需|不需|禁止|不必|未|没有|不要|勿|不得)/.test(raw),
    repeat:norm(i.repeatRole||raw.match(/重复|逐一|每次|循环|再次|分别|连续/)?.[0]),
    explicit:raw.match(/\d+(?:\.\d+)?(?:kg|cm|mm|米|件|只|个|次|组|颗|步)?/g)||[],
    parallel:!!(i.parallelGroup||r.parallelGroup),evidence:(i.fragments||[]).map(f=>norm(f[1]))};
}
function neighbor(r){
  if(!r)return '';
  return key([textOf(r),r.input?.repeatRole||'',r.input?.fragments?.map(f=>norm(f[1]))||[]]);
}
function frame(rows,j,n){
  return {prev:neighbor(rows[j-1]),next:neighbor(rows[j+n])};
}
function range(before,after,index,kind){
  if(kind==='move'||kind==='boundary'){
    let start=0,a=before.length,b=after.length;
    const identity=r=>key([neighbor(r),r.input?.boundary,r.standardDescription,r.code,r.input?.object,r.input?.tool]);
    while(start<a&&start<b&&identity(before[start])===identity(after[start]))start++;
    while(a>start&&b>start&&identity(before[a-1])===identity(after[b-1])){a--;b--}
    return [start,a-start,b-start];
  }
  return [Math.max(index,0),kind==='insert'?0:kind==='merge'?before.length-after.length+1:1,
    kind==='delete'?0:kind==='split'?after.length-before.length+1:1];
}
function links(c){
  const out=['text:'+c.text];
  if(c.concept&&c.object)out.push(key(['object',c.concept,c.object]));
  if(c.concept&&c.tool)out.push(key(['tool',c.concept,c.tool]));
  if(c.verb&&c.category)out.push(key(['class',c.verb,c.category]));
  return out;
}
function indexEntry(e){
  const {context:c,prev,next}=e;
  const shape=structural(e.kind);
  e.keys=shape?['sequence:'+c.text]:links(c);
  e.scene=key([shape?'sequence':'fields',c.station,c.text,c.material,c.tool,c.equipment,c.repeat,c.evidence,
    prev,next,shape?e.before.map(b=>norm(b.sourceText)):[]]);
  return e;
}
const same=(a,b)=>a===b||((a??'')===''&&(b??'')==='');
function changes(a,b,kind){
  const changed={};
  const manual=b.manualFields;
  for(const k of fields){
    const old=a.values[k],value=b.values[k];
    if(kind==='confirm'){
      const resolved=k==='mtmCode'?b.code:factors.includes(k)?b.parameters[k]:b[k]??value;
      if(resolved!=null&&resolved!=='')changed[k]=resolved;
    }else if(!same(old,value)){
      if(['noCount','heldConfirmed'].includes(k)&&!old&&!value)continue;
      if(b.values.mtmCode&&b.values.mtmCode!==a.values.mtmCode&&
        (b.linkedFields.includes(k)||k==='actionFamily'||factors.includes(k)&&!manual.includes(k)))continue;
      // A cascaded recalculation is evidence in the snapshot, not an extra decision.
      if(factors.includes(k)&&manual.length&&!manual.includes(k)&&value!=null&&
        b.parameterSources[k]&&!/人工/.test(b.parameterSources[k]))continue;
      if(!manual.includes(k)&&['quantity','frequency','standardDescription','actionFamily'].includes(k)
          &&same(a[k],value)&&old==null)continue;
      changed[k]=value;
    }
  }
  return changed;
}
function conflicts(e,prior){
  const first=new Set(),history=[],issues=[];
  for(const p of prior.filter(p=>p.status==='active'&&p.scene===e.scene).sort((a,b)=>byTime(b,a))){
    const overlap=e.fields.filter(k=>p.fields.includes(k)&&!first.has(k));
    if(!overlap.length)continue;
    history.push(p.id);
    overlap.forEach(k=>first.add(k));
    const diff=overlap.filter(k=>k==='sequence'?key(p.after)!==key(e.after):!same(p.patch[k],e.patch[k]));
    if(diff.length)issues.push({id:p.id,fields:diff,reason:'同一语境下再次修改，优先采用最新人工结果'});
  }
  return {history,issues};
}
export async function recordEdit(before,after,index,kind='edit'){
  required(Object.hasOwn(kinds,kind),'无法识别纠正操作。');
  const [j,n,m]=range(before,after,index,kind);
  if(!n&&!m)return null;
  const a=before.slice(j,j+n).map(snapshot),b=after.slice(j,j+m).map(snapshot);
  if(!structural(kind)&&(!a.length||!b.length))return null;
  const patch=structural(kind)?{}:changes(a[0],b[0],kind);
  if(!structural(kind)&&!Object.keys(patch).length)return null;
  const anchor=before[j]||before[j-1]||after[j];
  if(!anchor)return null;
  const context=features(anchor),neighbors=frame(before,j,n),now=Date.now();
  const corrected=unique(before.slice(j,j+n).flatMap(r=>r.memory?.ids||[r.memory?.id]).filter(Boolean));
  const entry=indexEntry({id:crypto.randomUUID(),kind,createdAt:now,updatedAt:now,
    context,...neighbors,position:j,anchorOffset:!before[j]&&before[j-1]?-1:0,
    before:a,after:b,patch,fields:structural(kind)?['sequence']:Object.keys(patch),
    scope:{station:context.station,material:context.material,tool:context.tool,equipment:context.equipment},
    exclusions:['工站或设备不符','否定、重复或控制状态不同','本次明确指定的值'],
    confirmations:kind==='confirm'?1:0,independentSources:1,hits:0,adoptions:0,lastUsed:null,
    status:'active',ruleVersion:anchor.ruleVersion||state.config?.rules?.版本||'',
    vocabularyVersion:state.config?.bpsVersion||'BPS6/2.0',corrected});
  await write(async s=>{
    const prior=await read(s.index('scene').getAll(entry.scene));
    const latest=prior.sort(byTime).at(-1);
    // Two commit events (e.g. Enter immediately followed by blur) can share
    // the same source transition. Identity includes the evidence and position.
    if(latest?.status==='active'&&latest.kind===kind&&latest.position===j&&
      Math.abs(now-latest.createdAt)<500&&key(latest.before)===key(a)&&key(latest.after)===key(b)){
      entry.id=latest.id;
      return;
    }
    if(latest&&latest.createdAt>=entry.createdAt)entry.updatedAt=entry.createdAt=latest.createdAt+1;
    Object.assign(entry,conflicts(entry,prior));
    await read(s.add(entry));
  });
  session.add(entry.id);
  return entry.id;
}
async function setStatus(id,status){
  await write(async s=>{
    const row=await get(s,id);
    if(!row)return;
    if(status==='deleted')await read(s.delete(id));
    else await read(s.put({...row,status,updatedAt:Date.now()}));
  });
}
export async function undoEdit(id){
  if(id)await setStatus(id,'undone');
}


// Read only matching posting lists. The cache lives for one conversion, so the
// next one always sees newly committed edits, including changes from other tabs.
async function fetchGroups(cache,keys){
  const missing=unique(keys).filter(k=>!cache.has(k));
  for(let i=0;i<missing.length;i+=300){
    const batch=missing.slice(i,i+300);
    const lists=await query(s=>Promise.all(batch.map(k=>read(s.index('lookup').getAll(k)))));
    batch.forEach((k,j)=>cache.set(k,lists[j].filter(e=>e.status==='active')));
  }
}
function bump(counts,id,adopt=false){
  const count=counts.get(id)||{hits:0,adoptions:0};
  if(adopt)count.adoptions++;
  else count.hits++;
  counts.set(id,count);
}
async function account(counts){
  if(!counts.size)return;
  await write(s=>Promise.all(Array.from(counts,async ([id,n])=>{
    const row=await get(s,id);
    if(!row||row.status!=='active')return;
    row.hits+=n.hits;
    row.adoptions+=n.adoptions;
    if(n.adoptions)row.lastUsed=Date.now();
    await read(s.put(row));
  })));
}
const sourceKey=k=>({quantity:'数量',frequency:'频率',重量kg:'重量档',距离cm:'距离档'})[k]||k;
const protectedValue=(r,k)=>[k,sourceKey(k)].some(f=>r.input?.manualFields?.includes(f)||
  /^(?:人工|已确认|原文|工站|设备配置|物料配置)/.test(r.parameterSources?.[f]||''));
function setValues(i,patch){
  const out={...i,parameters:{...i.parameters}};
  for(const [k,v] of Object.entries(patch)){
    if(!fields.includes(k))continue;
    if(factors.includes(k)){
      if(v==null||v==='')delete out.parameters[k];
      else out.parameters[k]=v;
    }else out[k]=v;
  }
  return out;
}
function remember(r,entries,level,applied,conflict,anchor,reason){
  const ids=unique([...(r.memory?.ids||[]),...entries.map(e=>e.id)]);
  const memory={id:entries[0].id,ids,level,reason,conflict,anchor,fields:applied};
  const status=r.input.noCount?'不计时':conflict||r.audit?.issues?.length?'待核实':'历史纠正';
  return {...r,memory,eligible:false,outputState:status,status,reviewLevel:status,reviewStatus:status,
    reviewReason:conflict?'相似语境存在不同纠正，请核实当前候选。':
      r.audit?.issues?.length?reason+' · '+r.reviewReason:reason};
}
function isExplicit(r){
  return !!(r.eligible||r.input?.manualFields?.length||r.input?.confirmation);
}
function sequenceAt(rows,e,j){
  const n=e.before.length;
  if(j<0||j+n>rows.length)return false;
  const {prev,next}=frame(rows,j,n);
  if(e.prev!==prev||e.next!==next)return false;
  return e.before.every((a,i)=>{
    const r=rows[j+i];
    return !isExplicit(r)&&norm(a.sourceText)===textOf(r)&&
      key(a.fragments.map(f=>norm(f[1])))===key((r.input.fragments||[]).map(f=>norm(f[1])));
  });
}
function reshape(rows,e,j,project){
  const old=rows.slice(j,j+e.before.length);
  const anchor=rows[j+e.anchorOffset],ids=new Map(),offsets=new Map();
  e.before.forEach((a,index)=>{
    const row=old[index],pos=positions(row);
    a.segmentIds.forEach((id,n)=>ids.set(id,row.input.segmentIds?.[n]??id));
    a.positions.forEach((p,n)=>{
      if(pos[n])offsets.set(p.segmentId,(pos[n].start||0)-(p.start||0));
    });
  });
  const used=new Set();
  const result=e.after.map(a=>{
    if(e.kind==='move'){
      const candidates=e.before.map((x,k)=>({x,k})).filter(({x,k})=>!used.has(k)&&x.sourceText===a.sourceText);
      const match=candidates.find(({x})=>x.standardDescription===a.standardDescription&&x.code===a.code)||candidates[0];
      required(match,'纠正记录中的动作顺序不完整。');
      used.add(match.k);
      const row=old[match.k];
      return remember(row,[e],'L1',['sequence'],false,features(row),kinds[e.kind]);
    }
    const base=old[0]||anchor;
    const validIds=unique(old.flatMap(r=>r.input.segmentIds||[]));
    const currentId=id=>ids.get(id)??(validIds.includes(id)?id:validIds[0]||id);
    const segmentIds=unique(a.segmentIds.map(currentId));
    const spans=(a.spans||a.positions).map(p=>({...p,segmentId:currentId(p.segmentId),
      start:(p.start||0)+(offsets.get(p.segmentId)||0),end:(p.end||0)+(offsets.get(p.segmentId)||0)}));
    const fragments=a.fragments.map(([id,q])=>[currentId(id),q]);
    const i=setValues({inputMode:base.input.inputMode,station:base.station,groupId:base.groupId,
      timestamp:a.timestamp,parallelGroup:a.parallelGroup,evidence:a.evidence,
      segmentIds,spans,fragments,sourceText:a.sourceText,boundary:a.boundary,observations:[],
      evidenceUnits:old.flatMap(r=>r.input.evidenceUnits||[]).filter(u=>segmentIds.includes(u.segmentId)),
      manualFields:[],historyFields:unique([...a.manualFields,'standardDescription'])},a.values);
    i.standardDescription=i.standardDescription||a.standardDescription;
    i.actionFamily=i.actionFamily||a.actionFamily;
    const template={sourceText:a.sourceText,standardDescription:i.standardDescription,input:i,
      projected:true,correctionAnchor:a.context,originalEvidence:spans,trace:{events:spans},
      semanticActionIds:old.flatMap(r=>r.semanticActionIds||[]),
      bpsHits:old.flatMap(r=>r.bpsHits||[]).filter(x=>a.sourceText.includes(x.word)),
      parameters:{},parameterSources:{},ruleVersion:base.ruleVersion};
    const row=project(template,i);
    return remember(row,[e],'L1',['sequence'],false,features(row),kinds[e.kind]);
  });
  rows.splice(j,old.length,...result);
}
// A subsequent change may refer to the output of a previous split or insertion.
// Each structural record runs at most once in a conversion, in journal order.
async function sequences(rows,cache,counts,project){
  const seen=new Set();
  let changed=false;
  while(rows.length){
    const locations=new Map();
    rows.forEach((r,i)=>{
      const token='sequence:'+textOf(r);
      if(!locations.has(token))locations.set(token,[]);
      locations.get(token).push(i);
    });
    await fetchGroups(cache,[...locations.keys()]);
    const next=new Map();
    for(const [token,indices] of locations){
      for(const e of cache.get(token)){
        if(seen.has(e.id))continue;
        const best=next.get(e.scene);
        if(best&&byTime(best.e,e)>=0)continue;
        const possibilities=indices.filter(i=>{
          const x=features(rows[i]);
          return ['station','material','tool','equipment','negative','parallel','repeat','hand'].every(f=>x[f]===e.context[f]);
        })
          .map(i=>i-e.anchorOffset).filter(j=>sequenceAt(rows,e,j));
        if(!possibilities.length)continue;
        const j=possibilities.sort((a,b)=>Math.abs(a-e.position)-Math.abs(b-e.position))[0];
        next.set(e.scene,{e,j});
      }
    }
    if(!next.size)break;
    let progress=false;
    for(const {e,j} of [...next.values()].sort((a,b)=>byTime(a.e,b.e))){
      if(!sequenceAt(rows,e,j))continue;
      for(const p of cache.get(e.keys[0]))if(p.scene===e.scene)seen.add(p.id);
      bump(counts,e.id);
      reshape(rows,e,j,project);
      bump(counts,e.id,true);
      progress=changed=true;
    }
    if(!progress)break;
  }
  return changed;
}

const important=['negative','parallel','repeat','completion','relation','control','direction','origin','target','hand','equipment','tool'];
function classify(c,e,neighbors){
  const a=e.context;
  if(important.some(k=>a[k]!==c[k])||key(a.explicit)!==key(c.explicit))return null;
  const adjacent=Number(neighbors.prev===e.prev)+Number(neighbors.next===e.next);
  const sameStation=c.station===a.station,object=a.object===c.object&&a.material===c.material;
  const exact=c.text===a.text&&object&&key(c.evidence)===key(a.evidence);
  const structure=(c.verb&&c.verb===a.verb||c.concept&&c.concept===a.concept)&&
    c.purpose===a.purpose&&c.category===a.category&&!!(c.object||c.tool);
  if(!exact&&!structure)return null;
  const local=sameStation&&object;
  if(exact&&local&&adjacent===2)return {level:'L1',rank:100};
  if(!structure&&(!local||!c.object&&!c.tool))return null;
  if(local&&exact&&adjacent>0)return {level:'L4',rank:85+adjacent};
  if(local&&structure&&adjacent===2)return {level:'L4',rank:80};
  if(structure&&object&&adjacent>=1&&!a.station)return {level:'L2',rank:70+adjacent};
  if(structure&&sameStation&&adjacent===2&&object)return {level:'L2',rank:68};
  if(structure&&adjacent>=1&&c.category)return {level:'L3',rank:50+adjacent};
  return null;
}
const semantic=['actionFamily','verb'];
const contextual=[...semantic,'抓取','放置','类型','难搬','重量档','重量kg','距离cm','距离档'];
function allowed(row,match,f){
  const {level,e}=match;
  // Exact personal edits are explicit overrides. A neighbour or an automatic
  // profile inference must never gain the same privileges.
  const local=level==='L1'&&e.kind==='edit';
  const paired=({重量kg:'重量档',重量档:'重量kg',距离cm:'距离档',距离档:'距离cm'})[f];
  if(row.input.manualFields?.some(k=>k===f||k===paired))return false;
  if(!local&&protectedValue(row,f))return false;
  if(f==='mtmCode'&&e.patch[f]){
    if(!state.config.rules.编码.允许清单.includes(e.patch[f]))return false;
    if(row.input.manualFields?.some(k=>factors.includes(k)||k==='actionFamily'))return false;
    if(!local&&factors.some(k=>protectedValue(row,k)&&e.after[0].parameters[k]!=null&&
      row.parameters[k]!==e.after[0].parameters[k]))return false;
  }
  if(level==='L1')return true;
  if(level==='L4'){
    if(!contextual.includes(f))return false;
    if(factors.includes(f)&&e.before[0]?.actionFamily!==row.actionFamily)return false;
    return true;
  }
  return semantic.includes(f);
}
function proposals(matches,row,f){
  const result=[];
  for(const m of matches){
    if(!Object.hasOwn(m.e.patch,f)||!allowed(row,m,f))continue;
    if(result.some(o=>o.e.scene===m.e.scene))continue;
    result.push({...m,value:m.e.patch[f]});
  }
  for(const item of result){
    const voters=result.filter(x=>same(x.value,item.value));
    item.support=new Set(voters.map(x=>key([x.e.context.text,x.e.context.station,x.e.context.material]))).size;
    item.confirmations=voters.reduce((n,x)=>n+x.e.confirmations,0);
  }
  return result.filter(x=>x.level!=='L3'||x.support>=2)
    .sort((x,y)=>y.rank-x.rank||y.support-x.support||y.confirmations-x.confirmations||byTime(y.e,x.e));
}
function applyFields(r,c,neighbors,cache,counts,project){
  if(r.eligible||r.input?.confirmation)return r;
  const entries=new Map(links(c).flatMap(k=>cache.get(k)||[]).map(e=>[e.id,e]));
  const matches=[];
  for(const e of entries.values()){
    const m=classify(c,e,neighbors);
    if(m){matches.push({...m,e});bump(counts,e.id)}
  }
  if(!matches.length)return r;
  matches.sort((a,b)=>byTime(b.e,a.e));
  const patch={},chosen=new Map();
  let conflict=false;
  for(const f of unique(matches.flatMap(m=>m.e.fields))){
    const [best,...others]=proposals(matches,r,f);
    if(!best)continue;
    if(others.some(o=>o.rank===best.rank&&!same(o.value,best.value)))conflict=true;
    patch[f]=best.value;
    chosen.set(f,best);
  }
  // Changing a factor invalidates a previously pinned code. A later explicit
  // code can still supersede the dependent fields in one linked operation.
  const code=chosen.get('mtmCode');
  if(code&&[...chosen].some(([f,m])=>(f==='actionFamily'||factors.includes(f))&&byTime(m.e,code.e)>0)){
    chosen.delete('mtmCode');delete patch.mtmCode;
  }
  if(!chosen.size)return r;
  const historyFields=unique([...(r.input.historyFields||[]),...chosen.keys()]);
  const i={...setValues(r.input,patch),historyFields};
  if(i.actionFamily!==r.input.actionFamily&&!Object.hasOwn(patch,'类型'))delete i.parameters.类型;
  if(i.actionFamily!==r.input.actionFamily||patch.mtmCode)i.guessed=false;
  const exactEdits=[...chosen].filter(([,m])=>m.level==='L1'&&m.e.kind==='edit').map(([k])=>k);
  const projected=project({...r,exactEdits},i);
  const uses=new Map();
  for(const [f,m] of chosen){
    if(f==='mtmCode'&&m.value&&projected.code!==m.value){conflict=true;continue}
    if(factors.includes(f)&&m.value!=null&&projected.parameters?.[f]!==m.value)continue;
    if(['quantity','frequency','actionFamily'].includes(f)&&m.value!=null&&projected[f]!==m.value)continue;
    uses.set(m.e.id,m);
  }
  if(!uses.size)return r;
  for(const id of uses.keys())bump(counts,id,true);
  const list=[...uses.values()].sort((a,b)=>b.rank-a.rank||byTime(b.e,a.e));
  const level=list[0].level;
  const reason=({L1:'原文、对象与前后动作一致',L2:'相同动作结构',L3:'多个独立案例支持的动作类别',L4:'相同工站、物料与操作条件'})[level];
  return remember(projected,list.map(m=>m.e),level,[...chosen.keys()],conflict,c,reason);
}
// V2.1 corrections are anchored to the former evidence boundaries. Check both
// layouts BEFORE counting a hit. A saved merge/delete needs its neighbours,
// so keep those edges with it. No test runs of the journal or double writes.
async function chooseLayout(layout,cache){
  const {legacy,rows,chunks}=layout;
  const changes=new Set(chunks.filter(c=>c.old!==c.rows));
  if(!changes.size)return rows;
  const group=new Map(),keys=[];
  for(const chunk of chunks){
    for(const row of new Set([...chunk.old,...chunk.rows])){
      group.set(row,chunk);
      keys.push('sequence:'+textOf(row),'text:'+textOf(row));
    }
  }
  await fetchGroups(cache,keys);
  if(!keys.some(k=>cache.get(k)?.length))return rows;
  function anchors(list){
    const found=new Map();
    for(const [i,r] of list.entries()){
      const c=features(r),neighbors=frame(list,i,1);
      for(const e of cache.get('text:'+textOf(r))||[]){
        const match=classify(c,e,neighbors);
        if(match?.level!=='L1'||!e.fields.some(f=>allowed(r,{...match,e},f)))continue;
        found.set(e.id,{e,span:list.slice(Math.max(0,i-1),i+2)});
      }
      for(const e of cache.get('sequence:'+textOf(r))||[]){
        const j=i-e.anchorOffset;
        if(!['station','material','tool','equipment','negative','parallel','repeat','hand'].every(f=>c[f]===e.context[f]))continue;
        if(sequenceAt(list,e,j))found.set(e.id,{e,span:list.slice(Math.max(0,j-1),j+e.before.length+1)});
      }
    }
    return found;
  }
  const before=anchors(legacy),after=anchors(rows),choice=new Map();
  function vote(hits,other,old){
    for(const [id,{e,span}] of hits){
      if(other.has(id))continue;
      for(const row of span){
        const chunk=group.get(row);
        if(!changes.has(chunk))continue;
        const prev=choice.get(chunk);
        if(!prev||byTime(prev.e,e)<0)choice.set(chunk,{old,e});
      }
    }
  }
  vote(before,after,true);vote(after,before,false);
  return chunks.flatMap(c=>choice.get(c)?.old?c.old:c.rows);
}

export async function recall(input,project,layout=null){
  const cache=new Map(),counts=new Map();
  const rows=(layout?await chooseLayout(layout,cache):input).slice();
  const changed=await sequences(rows,cache,counts,project);
  const contexts=rows.map(features);
  await fetchGroups(cache,contexts.flatMap(links));
  const out=rows.map((r,j)=>{
    const row=applyFields(r,contexts[j],frame(rows,j,1),cache,counts,project);
    if(!changed)return row;
    const stepId=String(j+1);
    return {...row,stepId,input:{...row.input,stepId}};
  });
  try{await account(counts)}
  catch(err){out.usageWarning='已应用历史纠正，使用次数未保存。'+err.message}
  return out;
}

// V2 files contain only locally committed human patches and their audit history.
// Never admit V1 candidates, test batches or arbitrary worker state as corrections.
const record=x=>x&&typeof x==='object'&&!Array.isArray(x);
const nonnegative=x=>Number.isSafeInteger(x)&&x>=0;
const string=x=>typeof x==='string';
function validateValue(k,v){
  required(fields.includes(k));
  if(v==null||v==='')return;
  if(k==='mtmCode')required(state.config.rules.编码.允许清单.includes(v),'纠正文件含有不适用的 MTM 代码。');
  else if(k==='actionFamily')required(Object.hasOwn(state.config.rules.句型,v)||v==='PROC');
  else if(['quantity','frequency'].includes(k))required(Number.isFinite(v)&&v>0);
  else if(['距离cm','重量kg'].includes(k))required(Number.isFinite(v)&&v>=0);
  else if(['heldConfirmed','noCount','难搬'].includes(k))required(typeof v==='boolean');
  else if(k==='距离档')required([1,2,3].includes(v));
  else if(k==='重量档')required(['轻','中','重'].includes(v));
  else if(k==='抓取')required(['容易','困难','满手'].includes(v));
  else if(k==='放置')required(['大约','松弛','紧密'].includes(v));
  else if(k==='类型')required(state.config.rules.编码.条件表.some(r=>r.条件.类型===v));
  else required(string(v));
}
function parseEntry(row){
  required(record(row)&&Object.hasOwn(kinds,row.kind)&&string(row.id)&&/^[a-zA-Z0-9-]{1,100}$/.test(row.id));
  const {createdAt,updatedAt,position,anchorOffset,context:c,kind,before,after,patch}=row;
  required([createdAt,updatedAt,position,row.hits,row.adoptions,row.confirmations].every(nonnegative)&&
    row.adoptions<=row.hits&&[-1,0].includes(anchorOffset)&&['active','disabled','undone'].includes(row.status));
  required(record(c)&&string(c.text)&&string(c.station)&&string(row.prev)&&string(row.next)&&
    Array.isArray(c.explicit)&&Array.isArray(c.evidence)&&record(patch));
  const validContext=x=>record(x)&&['text','station','material','tool','equipment','verb','object','concept',
    'category','origin','target','hand','repeat','control','completion','relation','direction','purpose'].every(k=>string(x[k]));
  required(validContext(c)&&typeof c.negative==='boolean'&&typeof c.parallel==='boolean');
  required(Array.isArray(before)&&Array.isArray(after)&&before.length+after.length>0);
  if(!structural(kind))required(before.length===1&&after.length===1&&Object.keys(patch).length);
  if(kind==='move')required(before.length===after.length&&key(before.map(a=>a.sourceText).sort())===key(after.map(a=>a.sourceText).sort()));
  if(kind==='insert')required(before.length===0&&after.length===1);
  if(kind==='delete')required(before.length===1&&after.length===0);
  if(kind==='split')required(before.length===1&&after.length>=2);
  if(kind==='merge')required(before.length>=2&&after.length===1);
  for(const a of [...before,...after]){
    required(record(a)&&string(a.sourceText)&&record(a.values)&&Array.isArray(a.segmentIds)&&
      Array.isArray(a.fragments)&&a.fragments.every(f=>Array.isArray(f)&&string(f[1]))&&
      Array.isArray(a.positions)&&Array.isArray(a.manualFields)&&a.manualFields.every(string));
    required(validContext(a.context)&&a.positions.every(p=>record(p)&&string(p.quote)));
    if(a.spans)required(Array.isArray(a.spans)&&a.spans.every(p=>record(p)&&string(p.quote)));
    required(a.linkedFields?.every(string)&&a.segmentIds.every(id=>string(id)||nonnegative(id)));
    for(const [k,v] of Object.entries(a.values))validateValue(k,v);
    validateValue('actionFamily',a.actionFamily);
  }
  for(const [k,v] of Object.entries(patch))validateValue(k,v);
  required(Array.isArray(row.corrected)&&row.corrected.every(string)&&Array.isArray(row.history)&&row.history.every(string));
  required(Array.isArray(row.issues)&&row.issues.every(x=>record(x)&&string(x.id)&&string(x.reason)&&
    Array.isArray(x.fields)&&x.fields.every(f=>fields.includes(f)||f==='sequence')));
  required(structural(kind)||key(changes(before[0],after[0],kind))===key(patch),
    '修改字段与人工操作记录不符，未导入。');
  return indexEntry({...row,fields:structural(kind)?['sequence']:Object.keys(patch),
    confirmations:kind==='confirm'?1:0,independentSources:1});
}
async function restore(file){
  const doc=JSON.parse(await file.text());
  required(doc?.schema===SCHEMA&&Array.isArray(doc.entries),'请选择“备份纠正记录”导出的 V2.x 文件。旧版备份请在原学习中心恢复。');
  const entries=doc.entries.map(parseEntry).sort(byTime);
  return write(async s=>{
    let added=0;
    for(const e of entries){
      const current=await get(s,e.id);
      if(current){
        required(current.scene===e.scene&&key(current.patch)===key(e.patch)&&key(current.after)===key(e.after),
          '同一记录编号包含不同内容，已取消整次导入。');
        continue;
      }
      const peers=await read(s.index('scene').getAll(e.scene));
      const prior=peers.filter(x=>byTime(x,e)<0);
      const {history,issues}=conflicts(e,prior);
      e.history=unique([...e.history,...history]);
      e.issues=[...e.issues,...issues.filter(x=>!e.issues.some(o=>o.id===x.id))];
      await read(s.add(e));
      added++;
    }
    return {added,skipped:entries.length-added};
  });
}
const date=x=>x?new Date(x).toLocaleString('zh-CN',{hour12:false}):'—';
const label=k=>names[k]||k;
const value=x=>typeof x==='boolean'?(x?'是':'否'):x==null||x===''?'自动':String(x);
const shortened=(x,n=90)=>x?.length>n?x.slice(0,n)+'…':x;
const describe=a=>a.map(x=>[x.standardDescription||x.sourceText,x.code].filter(Boolean).join(' · ')).join(' / ')||'无';
function delta(e){
  if(structural(e.kind))return describe(e.before)+' → '+describe(e.after);
  if(e.kind==='confirm')return '确认当前结果 · '+describe(e.after);
  const old=e.before[0];
  return e.fields.map(k=>{
    const prev=old.values[k]??old.parameters[k]??(k==='mtmCode'?old.code:old[k]);
    return label(k)+' '+value(prev)+' → '+value(e.patch[k]);
  }).join('　');
}
function summarize(entries){
  const covered=new Map(),statuses=new Map(),counts=new Map();
  let hits=0,adoptions=0,again=0,corrections=0,active=0,added=0,conflicts=0,confirmed=0;
  for(const e of entries){
    hits+=e.hits;
    adoptions+=e.adoptions;
    if(e.status==='undone'){statuses.set(e.id,'已撤销');continue}
    if(e.kind==='confirm')confirmed++;
    else{
      corrections++;
      const action=e.context.verb||e.context.text;
      counts.set(action,(counts.get(action)||0)+1);
      if(e.corrected.length)again++;
    }
    if(session.has(e.id))added++;
    if(e.issues.length)conflicts++;
    if(e.status==='disabled'){statuses.set(e.id,'已停用');continue}
    const seen=covered.get(e.scene)||new Set();
    const live=e.fields.some(f=>!seen.has(f));
    statuses.set(e.id,live?'生效中':'历史版');
    if(live)active++;
    for(const k of e.fields)seen.add(k);
    covered.set(e.scene,seen);
  }
  const frequent=[...counts].sort((a,b)=>b[1]-a[1]).slice(0,5);
  return {active,hits,adoptions,again,corrections,confirmed,added,conflicts,frequent,statuses};
}
const btn=(action,title,id='',style='')=>'<button type="button" data-journal="'+action+'" data-id="'+h(id)+'" class="'+style+'">'+title+'</button>';
function renderEntry(e,status){
  const title=shortened((e.before[0]||e.after[0]).sourceText);
  const attrs=[
    ['记录编号',e.id],['原文位置','第 '+(e.position+1)+' 行'],['工站',e.context.station||'未指定'],
    ['物料 / 工具',[e.context.material,e.context.tool].filter(Boolean).join(' / ')||'未指定'],
    ['原结果',describe(e.before)],['人工结果',describe(e.after)],
    ['最近采用',date(e.lastUsed)],['修改时间',date(e.updatedAt)],
    ['人工确认',e.confirmations+' 次'],['独立来源',e.independentSources+' 个'],
    ['规则 / 词库',[e.ruleVersion,e.vocabularyVersion].filter(Boolean).join(' / ')],
    ['历史关联',e.history.join('、')],['再次纠正',e.corrected.join('、')]
  ];
  const switches=status==='已撤销'?'':btn('toggle',status==='已停用'?'启用':'停用',e.id);
  const rollback=e.history.length&&e.status==='active'?btn('rollback','回滚',e.id):'';
  return '<article class="cj-item"><div class="cj-main"><div class="cj-caption"><b>'+h(kinds[e.kind])+'</b><span class="'+(status==='生效中'?'cj-active':'')+'">'+status+'</span>'+
    (e.issues.length?'<span class="cj-alert">存在修订</span>':'')+'<time>'+h(date(e.createdAt))+'</time></div>'+
    '<strong>'+h(title)+'</strong><p>'+h(shortened(delta(e),200))+'</p>'+
    '<small>'+h(e.context.station||'未指定工站')+'　命中 '+e.hits+' 次　采用 '+e.adoptions+' 次</small>'+
    '<details><summary>查看证据与版本</summary><dl>'+attrs.filter(a=>a[1]).map(([k,v])=>'<dt>'+k+'</dt><dd>'+h(v)+'</dd>').join('')+'</dl>'+
    e.issues.map(x=>'<p class="cj-alert">'+h(x.reason)+' · '+h(x.fields.map(label).join('、'))+' · '+h(x.id)+'</p>').join('')+
    '<details><summary>原文范围、参数与修改明细</summary><pre>'+h(JSON.stringify({原始:e.before,修正:e.after,变更:e.patch,范围:e.scope,排除:e.exclusions},null,2))+'</pre></details></details></div>'+
    '<div class="cj-actions">'+switches+rollback+btn('delete','删除',e.id,'cj-danger')+'</div></article>';
}
async function legacyCount(){
  try{
    const {catalogue}=await import('./learning/store.js?v=112');
    const {items}=await catalogue(-1,{indexOnly:true});
    return items.filter(e=>e.status==='candidate').length;
  }catch{return '暂不可用'}
}
const pagesize=12;
// Read-only reference view. No IDB writes, and this list never enters a user backup.
export function renderReferences(host,back,{entries}){
  const priority=entries.filter(e=>e.priority).length;
  const conditional=entries.filter(e=>e.conditional).length;
  const zero=entries.filter(e=>!e.units.length).length;
  host.innerHTML='<header><div><h2>内置参考库 · '+entries.length.toLocaleString('zh-CN')+' 条</h2>'+
    '<p>同句直接匹配，相似句按当前参数重算。个人纠正优先。</p></div>'+
    btn('mine','返回个人纠正')+'</header>'+
    '<div class="cj-tools"><h3>参考动作</h3><input type="search" aria-label="搜索内置参考" placeholder="搜索原文、编号或代码">'+
    '<select aria-label="筛选内置参考"><option value="">全部参考</option>'+
    '<option value="priority">重点复核 · '+priority+'</option>'+
    '<option value="conditional">需核实条件 · '+conditional+'</option>'+
    '<option value="excluded">不独立计时 · '+zero+'</option></select></div>'+
    '<div class="cj-list"></div><footer></footer>';
  let page=0;
  const search=host.querySelector('input'),filter=host.querySelector('select');
  const index=entries.map(e=>({e,key:norm([e.id,e.text,...e.units.flatMap(u=>[u.code,u.action]),e.review].join(' '))}));
  const details=(e,u)=>{
    const points=Array.from(e.text);
    const source=u.spans.map(([a,b])=>points.slice(a,b).join('')).join(' ／ ');
    const factors=Object.entries(u.facts||{}).map(([k,v])=>k+' '+v+(u.inferred?.includes(k)?'（推断）':''));
    return '<p><b>'+h(u.code)+'</b>　'+h(u.action||source)+'</p>'+
      (u.action?'<p>原文　'+h(source)+'</p>':'')+'<p>'+
      h([...factors,u.unitOnly?'数量待核实':'数量 '+u.q,'频率 '+u.f,
        u.defaults?.length?'默认项为'+u.defaults.join('、'):''].filter(Boolean).join(' · '))+'</p>';
  };
  function card({e}){
    return '<article class="cj-item"><div class="cj-main"><div class="cj-caption"><b>'+
      h(e.units.map(u=>u.code+(u.unitOnly?' × ?':u.q!==1?' × '+u.q:'')).join(' → ')||'不独立计时')+
      '</b><span>'+h(e.id)+'</span>'+(e.priority?'<span>重点复核</span>':'')+
      (e.conditional?'<span class="cj-alert">需核实条件</span>':'')+
      '</div><strong>'+h(e.text).replaceAll('\n','<br>')+'</strong>'+
      (e.review?'<p>'+h(e.review)+'</p>':'')+(e.units.length?
        '<details><summary>参考参数与原文依据</summary>'+e.units.map(u=>details(e,u)).join('')+'</details>':'')+
      '</div></article>';
  }
  function draw(reset){
    if(reset)page=0;
    const words=norm(search.value).split(' ').filter(Boolean),f=filter.value;
    const list=index.filter(({e,key})=>(!f||(f==='excluded'?!e.units.length:e[f]))&&words.every(w=>key.includes(w)));
    const count=Math.max(1,Math.ceil(list.length/pagesize));
    host.querySelector('.cj-list').innerHTML=list.slice(page*pagesize,(page+1)*pagesize).map(card).join('')||
      '<div class="cj-empty">没有符合条件的内置参考。</div>';
    host.querySelector('footer').innerHTML='<span>共 '+list.length+' 条　'+(page+1)+' / '+count+' 页</span>'+
      (page?btn('prev','上一页'):'')+(page+1<count?btn('next','下一页'):'');
  }
  search.oninput=filter.onchange=()=>draw(true);
  host.onclick=async event=>{
    const action=event.target.closest('[data-journal]')?.dataset.journal;
    if(action==='mine')return back();
    if(action==='prev'||action==='next'){
      page+=action==='next'?1:-1;
      draw(false);host.scrollIntoView({block:'start'});
    }
  };
  draw(true);
}

export async function mountCorrections(element,notify=()=>{}){
  let page=0,filter='',search='',busy=false;
  const host=document.createElement('section');
  host.className='correction-journal';
  host.setAttribute('aria-label','本机纠正知识');
  element.replaceChildren(host);
  const message=text=>{
    const status=host.querySelector('[role=status]');
    if(status)status.textContent=text;
    notify(text);
  };
  async function show(){
    const [records,candidates]=await Promise.all([all(),legacyCount()]);
    const entries=records.sort((a,b)=>byTime(b,a));
    const stats=summarize(entries);
    const metrics=[['有效记录',stats.active],['人工纠正',stats.corrections],['本次新增',stats.added],['实际采用',stats.adoptions]];
    host.innerHTML='<header><div><h2>纠正知识库</h2><p>个人纠正保存在本机，匹配时优先采用。</p></div>'+
      '<div class="cj-actions">'+btn('references',icon('book')+'内置参考库')+btn('backup',icon('export')+'备份纠正记录')+btn('restore',icon('import')+'导入备份')+
      '<input type="file" hidden accept=".json,application/json" aria-label="选择纠正备份"></div></header>'+
      '<div class="cj-metrics">'+metrics.map(([k,v])=>'<div><span>'+k+'</span><b>'+v+'</b></div>').join('')+'</div>'+
      '<p class="cj-counts">全部记录 '+entries.length+'　旧库候选 '+candidates+'　历史命中 '+stats.hits+'　再次纠正 '+stats.again+
      '　人工确认 '+stats.confirmed+'　冲突修订 '+stats.conflicts+'</p>'+
      '<p>命中表示符合检索条件，采用表示参与了本次结果。旧库候选保留原审核状态。</p>'+
      (stats.frequent.length?'<p><b>高频纠正</b>　'+stats.frequent.map(([k,n])=>h(shortened(k,22))+' × '+n).join('　')+'</p>':'')+
      '<div role="status" aria-live="polite"></div><div class="cj-tools"><h3>最近纠正</h3>'+
      '<input type="search" placeholder="搜索动作、物料、工站或代码" aria-label="搜索纠正记录" value="'+h(search)+'">'+
      '<select aria-label="筛选记录状态"><option value="">全部记录</option>'+
      ['生效中','有冲突','已停用','历史版','已撤销','本次新增'].map(x=>'<option'+(x===filter?' selected':'')+'>'+x+'</option>').join('')+
      '</select>'+btn('refresh','刷新')+'</div><div class="cj-list"></div><footer></footer>';
    function render(){
      const q=norm(search);
      const filtered=entries.filter(e=>{
        const ok=!filter||(filter==='有冲突'?e.issues.length:filter==='本次新增'?session.has(e.id):stats.statuses.get(e.id)===filter);
        return ok&&(!q||norm([e.id,e.context.text,e.context.station,e.context.material,e.context.tool,kinds[e.kind],delta(e),
          describe(e.after),describe(e.before)].join(' ')).includes(q));
      });
      const pages=Math.max(1,Math.ceil(filtered.length/pagesize));
      page=Math.min(page,pages-1);
      host.querySelector('.cj-list').innerHTML=filtered.slice(page*pagesize,(page+1)*pagesize)
        .map(e=>renderEntry(e,stats.statuses.get(e.id))).join('')||
        '<div class="cj-empty">'+(entries.length?'没有符合条件的记录。':'尚无纠正记录。修改或确认一条动作后，记录会显示在这里。')+'</div>';
      host.querySelector('footer').innerHTML='<span>共 '+filtered.length+' 条　'+(page+1)+' / '+pages+' 页</span>'+
        (page?btn('prev','上一页'):'')+(page+1<pages?btn('next','下一页'):'');
    }
    render();
    host.querySelector('input[type=search]').oninput=e=>{search=e.target.value;page=0;render()};
    host.querySelector('select').onchange=e=>{filter=e.target.value;page=0;render()};
    const upload=host.querySelector('input[type=file]');
    upload.onchange=async()=>{
      const file=upload.files[0];
      if(!file||busy)return;
      busy=true;
      try{
        const {added,skipped}=await restore(file);
        await show();
        message('已导入 '+added+' 条，跳过重复记录 '+skipped+' 条。');
      }catch(err){message('导入失败。'+err.message)}
      finally{upload.value='';busy=false}
    };
    host.onclick=async ev=>{
      const button=ev.target.closest('[data-journal]');
      if(!button||busy)return;
      const {journal:action,id}=button.dataset;
      const e=entries.find(x=>x.id===id);
      busy=true;
      try{
        if(action==='prev'||action==='next'){page+=action==='next'?1:-1;render();return}
        if(action==='references'){renderReferences(host,show,await api('daily/references'));return}
        if(action==='restore'){upload.click();return}
        if(action==='backup'){
          const doc={schema:SCHEMA,exportedAt:Date.now(),entries:await all()};
          saveBlob(new Blob([JSON.stringify(doc)],{type:'application/json'}),'MTM-纠正记录-'+new Date().toISOString().slice(0,10)+'.json');
          message('备份文件包含原文证据，请妥善保管。');
          return;
        }
        if(action==='delete'){
          if(!confirm('永久删除这条纠正记录？删除后无法撤销。'))return;
          await setStatus(id,'deleted');
        }
        if(action==='toggle')await setStatus(id,e.status==='disabled'?'active':'disabled');
        if(action==='rollback'){
          if(!confirm('撤销这次纠正，恢复此前仍有效的知识？'))return;
          await undoEdit(id);
        }
        await show();
        message(action==='refresh'?'已刷新。':'已更新本机记录，下次转换按最新状态匹配。');
      }catch(err){message('操作未完成。'+err.message)}
      finally{busy=false}
    };
  }
  host.textContent='正在读取本机纠正记录…';
  try{await show()}
  catch(err){
    host.innerHTML='<p role="status"></p>'+btn('retry','重试');
    host.onclick=()=>mountCorrections(element,notify);
    message('无法读取本机纠正记录。'+err.message);
  }
}
