// Learning is only entered after every first prediction is frozen and graded.
// A single representative can request diagnosis. No model answer is reused as
// supervision on the other members of its group.
import * as db from './store.js?v=112';
import {ensure} from './backup.js';
import {round} from './report.js?v=112';

export function brief({id,kind,status,level,hint,evidence,scope,exclude,reason,sourceType,ruleVersion}){
  return {id,kind,status,level,hint,evidence,scope,exclude,reason,sourceType,ruleVersion};
}
export function eligible(e){
  if(e.judgement?.units)return e.answer?.reviewedByUser && e.judgement.units.some(u=>u.eligible);
  return ['verified','reference'].includes(e.judgement?.validation) &&
    e.answer?.reviewedByUser && !e.firstPrediction?.error;
}

// Pre-select a handful of potentially affected verified cases. The Python
// layer rechecks scope and exclusions before replay. Never load holdout labels.
export async function regress(job,caseId,items) {
  const active=items.filter(k=>k.level==='L2' && k.status==='active');
  if(!active.length)return items;
  const witnesses=[];
  job.familyRows??=await db.familyIndex('learn');
  const seen=new Set();
  for(const row of job.familyRows){
    if(row.purpose!=='learn' || row.imported || row.withdrawn || job.revoked?.has(db.sourceKey(row)) ||
       (job.id===row.batchId && caseId===row.caseId)
       || seen.has(row.family))continue;
    if(!active.some(k=>row.sourceText.includes(k.trigger) || ['continuity','state'].includes(k.guard)))continue;
    const prior=job.localWitness && row.batchId===job.id?
      await job.localWitness(row):await db.loadEntry(row.batchId,row.caseId);
    if(!prior || prior.judgement?.validation!=='verified' || !prior.answer?.reviewedByUser)continue;
    witnesses.push({question:prior.question,answer:prior.answer});
    seen.add(row.family);
    if(witnesses.length>=6)break;
  }
  if(!witnesses.length)return items;
  const checked=await job.core('safety',{items,witnesses});
  return checked;
}

// The receiver recomputes evidence and runs the same local safety replay.
// It cannot call modelAvailable, start a download, or accept remote items.
export async function deriveShared(job,entry){
  const {caseId,question,firstPrediction,answer,judgement}=entry;
  ensure(eligible(entry) && judgement.validation==='verified','共享答案未通过本机核实。');
  const start=performance.now();
  const result=await job.core('learn',{question,firstPrediction,answer,judgement,
    purpose:'learn',batchId:job.id,available:false,grouped:false});
  ensure(!result.cancelled && !job.stop(),'已中断共享复核，可重新同步。');
  const items=await regress(job,caseId,result.items);
  const reflection={attempted:false,deferred:false,callCount:0,reason:'共享题目仅作本机规则复核'};
  entry.learning={items:items.map(brief),knowledgeIds:items.map(k=>k.id),reflection,
    reason:items.length?'':'未产生新的可复用知识',elapsedMs:round(performance.now()-start),callCount:0};
  return items;
}

async function one(job,entry,manual,groups,done,total,failed,pending){
  const {caseId,question,firstPrediction,answer,judgement,learning}=entry;
  const key=judgement.reflectionKey;
  const grouped=!!key && groups.has(key);
  const start=performance.now();
  let items=[],reflection=null,error='';
  try{
    if(key && !grouped && (manual || !job.batch.rejudging)){
      job.send('语义归因',done,total,failed,pending);
      if(job.available===undefined){
        try{job.available=await job.modelAvailable(false)}
        catch(err){job.available=false;job.unavailable=err.message}
      }
      if(job.cancelled())return false;
    }
    const result=await job.core('learn',{question,firstPrediction,answer,judgement,
      purpose:'learn',batchId:job.id,available:!!job.available&&!job.batch.rejudging,grouped});
    if(result.cancelled || job.cancelled())return false;
    reflection=result.reflection;
    if(reflection?.deferred && job.unavailable)reflection.reason=job.unavailable;
    if(reflection?.callCount && key)groups.add(key);
    job.send('校验适用范围',done,total,failed,pending);
    items=await regress(job,caseId,result.items);
  }catch(err){
    if(job.cancelled())return false;
    // Do not silently publish a proposal after its admission check failed.
    error=err.message||'本题学习未完成，已保留审核记录';
  }
  if(job.cancelled())return false;
  const elapsedMs=round(performance.now()-start);
  const snapshots=new Map((learning?.items||[]).map(k=>[k.id,k]));
  for(const item of items)snapshots.set(item.id,brief(item));
  const patch={
    receipts:learning?.receipts||[],items:[...snapshots.values()],knowledgeIds:[...snapshots.keys()],
    reflection,error,reason:items.length || error?'':'保留审核结果，暂无可复用的经验',
    elapsedMs:round((learning?.elapsedMs||0)+elapsedMs),
    callCount:(learning?.callCount||0)+(reflection?.callCount||0)
  };
  if(learning)patch.previousReason=learning.reflection?.reason||learning.error;
  job.send('保存学习记录',done,total,failed,pending);
  await job.commit({},[{caseId,learning:patch}],items,
    {stage:'学习',caseId,elapsedMs,callCount:reflection?.callCount||0,
      knowledgeIds:patch.knowledgeIds,grouped,version:job.version},job.version);
  if(items.length)job.version=await job.sync();
  entry.learning=patch;
  return true;
}

export async function learnBatch(job,manual=false){
  ensure(job.batch.purpose==='learn' && !job.batch.imported &&
    job.batch.frozenCount===job.batch.count,'该批次不允许写入学习资料');
  const phase=manual?'reflect':'learning';
  const {entries}=await db.loadBatch(job.id);
  const groups=new Set(entries.filter(e=>e.learning?.reflection?.callCount)
    .map(e=>e.judgement?.reflectionKey).filter(Boolean));
  const rows=manual?entries.filter(e=>e.learning?.reflection?.deferred || e.learning?.error):entries;
  if(!rows.length && job.batch.phase==='done')return job.id;
  await job.commit({phase:'learning',pausedFrom:phase,cancelled:false});
  let done=0,failed=0,pending=0;
  for(const entry of rows){
    if(job.stop())return job.suspend(phase);
    if(!job.batch.withdrawnCaseIds?.includes(entry.caseId) && eligible(entry) && (!entry.learning || manual)){
      const saved=await one(job,entry,manual,groups,done,rows.length,failed,pending);
      if(!saved)return job.suspend(phase);
    }
    if(entry.learning?.error || entry.judgement?.validation==='runtime')failed++;
    else if(!eligible(entry) || entry.learning?.reflection?.deferred)pending++;
    job.send('学习与保存',++done,rows.length,failed,pending);
  }
  await job.commit({phase:'done',rejudging:false,pausedFrom:'',lastLearnedVersion:job.version},[],[],
    {stage:'学习完成',done,failed,pending,version:job.version});
  return job.id;
}
