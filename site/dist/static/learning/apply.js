// A remote record is an input to a local audit, never an instruction to
// activate a mapping. Prediction and derivation happen outside IDB. Each
// single-question receipt is committed with its complete local audit trail.
import * as db from './store.js?v=112';
import {checkPrivacy,digest,ensure,references} from './backup.js';
import {makeShare,payloadJSON,shareId,SHARE_SCHEMA} from './remote.js';
import {Run} from './jobs.js?v=112';
import {deriveShared} from './teach.js?v=112';
import {round} from './report.js?v=112';

const key=db.sourceKey;
const same=(a,b)=>payloadJSON(a)===payloadJSON(b);
function refs(list) {
  ensure(Array.isArray(list),'共享来源需要逐题指定。');
  const map=new Map();
  for(const ref of list){
    ensure(typeof ref?.batchId==='string' && typeof ref.caseId==='string','共享来源编号无效。');
    map.set(key(ref),{batchId:ref.batchId,caseId:ref.caseId});
  }
  return map;
}

// Check user-selected references against immutable local evidence. Never
// trust a batch ID alone, including when processing a remote tombstone.
async function reconcile(id,state,payload,prior,sources,previousSources,equal) {
  const requested=refs(sources);
  const all=refs([...sources,...previousSources,...(prior?.sources||[])]);
  const owners=new Map(all.size?(await db.listBatches()).map(b=>[b.batchId,b]):[]);
  const guards=new Map(),keep=[],retired=[];
  if(equal && state==='active')
    for(const ref of prior.sources)requested.set(key(ref),ref);
  for(const ref of all.values()){
    const {batchId,caseId}=ref;
    const batch=owners.get(batchId);
    if(!batch)continue; // Local deletion already quarantined dependent knowledge.
    ensure(batch.purpose==='learn' && batch.sourceType==='synthetic' && !batch.imported && !batch.recheckedFrom &&
      (!batch.sharedId || batch.sharedId===id),'共享来源必须是本机已审核的合成学习题。');
    const entry=await db.loadEntry(batchId,caseId);
    ensure(entry && entry.question.sourceType==='synthetic' && await shareId(entry.question)===id &&
      entry.answer?.reviewedByUser && entry.judgement?.validation==='verified','共享来源的题目或审核记录不符。');
    guards.set(batchId,batch.rev);
    // Conflict resolution can move both matching and divergent local sources
    // into previousSources. The already matching evidence is still reusable.
    const reusable=state==='active' && !batch.withdrawnCaseIds?.includes(caseId) &&
      same(makeShare(batch,entry),payload);
    if(state==='active' && requested.has(key(ref))){
      ensure(!batch.withdrawnCaseIds?.includes(caseId),'该来源已被撤回，请重新核实后再采用。');
      ensure(reusable,'本机答案与共享版本不同，请先处理冲突。');
    }
    if(reusable)keep.push(ref);
    else retired.push(ref);
  }
  return {guards,keep,retired};
}

// Recompute a replacement without counting its own withdrawn evidence.
// Use the same revocation projection as the durable transaction.
async function project(job) {
  if(!job.revoked.size)return;
  const snapshot=await db.catalogue(-1,{indexOnly:true});
  ensure(snapshot.version===job.version,'知识版本已变更，请重新同步。');
  const items=snapshot.items.flatMap(item=>{
    const rows=references(item);
    if(!['active','candidate'].includes(item.status) || !rows.some(r=>job.revoked.has(key(r))))return [item];
    if(!item.counterexamples?.length && rows.every(r=>job.revoked.has(key(r))))return [];
    return [db.subtract(item,r=>job.revoked.has(key(r)))];
  });
  // The serial engine's next operation must restore the committed ledger,
  // including when this projection or the following receipt fails.
  job.invalidate();
  await job.core('sync',{version:job.version,reset:true,items});
}

async function prepare(job,meta,id,version,payload) {
  const batchId='Shared-'+id+'-V'+version;
  const doc=await job.core('parse',{kind:'questions',format:'json',
    text:JSON.stringify({schema:'mtm-learning-questions/1',batchId,cases:[payload.question]})});
  const question=doc.cases[0];
  const now=Date.now();
  const batch=job.batch={
    ...meta,batchId,sharedId:id,sharedVersion:version,sourceType:'synthetic',
    purpose:'learn',mode:'local',enhanced:false,fingerprint:doc.fingerprint,
    count:1,completed:1,failed:0,pending:0,createdAt:now,updatedAt:now,rev:1,frozenCount:1,phase:'done'
  };
  ensure(!job.stop(),'已中断共享复核，可重新同步。');
  // No answer, existing knowledge hint or model reaches this prediction.
  const firstPrediction=await job.predict(question,false);
  ensure(!firstPrediction.error && !firstPrediction.cancelled && !job.stop(),'共享题目的本机复算未完成，请重试。');
  const {ruleVersion,reviewedByUser,...labels}=payload.answer;
  const answers=await job.core('parse',{kind:'answers',format:'json',reviewed:true,batchId,
    text:JSON.stringify({schema:'mtm-learning-answers/1',batchId,ruleVersion,reviewedByUser,cases:[labels]})});
  const answer={...answers.cases[0],ruleVersion,reviewedByUser};
  const start=performance.now();
  const judgement=await job.core('judge',{question,firstPrediction,answer});
  ensure(judgement.validation==='verified','共享答案未通过本机规则复核，未写入学习库。');
  const entry={question,caseId:question.caseId,family:doc.families[0],firstPrediction,
    answer,judgement,gradingMs:round(performance.now()-start)};
  ensure(same(makeShare(batch,entry),payload),'共享来源复核不一致，未写入学习库。');
  batch.pending=judgement.verdict==='正确'?0:1;
  await project(job);
  const items=await deriveShared(job,entry);
  ensure(!job.stop(),'已中断共享复核，可重新同步。');
  batch.updatedAt=Date.now();
  return {batch,entry,items};
}

export async function applyShared({id,version,state,payload,sources=[],previousSources=[]},ctx) {
  ensure(typeof id==='string' && /^[0-9a-f]{64}$/.test(id) && Number.isSafeInteger(version) && version>0 &&
    Array.isArray(sources) && Array.isArray(previousSources) &&
    ['active','disabled','deleted'].includes(state),'共享记录编号、版本或状态无效。');
  const active=state==='active';
  checkPrivacy(payload);
  ensure(active ? payload?.schema===SHARE_SCHEMA && payload.question?.sourceType==='synthetic' &&
    payload.question.caseId==='Q1' && payload.answer?.caseId==='Q1' && payload.answer.reviewedByUser===true &&
    payload.ruleVersion===payload.answer.ruleVersion && await shareId(payload.question)===id :
    payload===null,'共享题目、审核答案或指纹不符。');
  const prior=await db.sharedHead(id);
  const payloadHash=active?await digest(payloadJSON(payload)):null;
  if(active){
    const current=await ctx.core('meta',{});
    ensure(payload.ruleHash===current.ruleHash && payload.ruleVersion===current.ruleVersion,
      '共享题目与本机规则版本不同，未写入学习库。');
  }
  const equal=!!prior && prior.state===state && prior.payloadHash===payloadHash;
  ensure(!prior || prior.version<version || prior.version===version && equal,
    '本机已有更新的共享记录或相同版本存在冲突，请重新同步。');
  const priorRefs=new Set(prior?.sources.map(key));
  const replay=equal && prior.version===version &&
    [...sources,...previousSources].every(ref=>priorRefs.has(key(ref)));
  if(replay)return {sources:prior.sources,knowledgeIds:prior.knowledgeIds,changed:false,...(prior.note && {note:prior.note})};

  const {guards,keep,retired}=await reconcile(id,state,payload,prior,sources,previousSources,equal);
  const job=new Run(ctx);
  job.revoked=new Set(retired.map(key));
  job.version=active && !keep.length ? await job.sync() : await db.headVersion();
  const head={id,version,state,payloadHash,sources:active?keep:retired};
  let reviewed={};
  if(active){
    if(!keep.length){
      if(equal || sources.length){
        head.note='本机来源已移除，未重新创建或恢复知识。';
      }else{
        reviewed=await prepare(job,await job.core('meta',{}),id,version,payload);
        head.sources=[{batchId:reviewed.batch.batchId,caseId:'Q1'}];
        if(!reviewed.items.length)head.note='已完成本机复核，未产生新的可复用知识。';
      }
    }
  }
  ensure(!job.stop(),'已中断共享复核，可重新同步。');
  return db.commitShared({head,prior,guards,retired,version:job.version,...reviewed});
}
