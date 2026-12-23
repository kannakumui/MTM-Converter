// Automatic tasks live on this device. Only reviewed learning sources have
// a path from the private workspace into the versioned, shared local ledger.
import {queueDB,subtract} from './store.js?v=112';
import {viewFirst} from './jobs.js?v=112';
import {ensure,unique,checkPrivacy,checkBatch,checkPrediction,checkQuestion,checkDetails,references} from './backup.js';

const {get,read,query,write,install,audit,validateAdmissions,commitVersion,guardSplit,
  families,BATCH,LEDGER,LIVE}=queueDB;
const TASKS=['autoTasks','autoCases'];
const DATA=['autoAnswers','autoPredictions','autoKnowledge','autoEvents'];
const LEDGER_WRITE=[...BATCH,...LEDGER,'logs'];
const range=(...prefix)=>IDBKeyRange.bound(prefix,[...prefix,[]],false,true);
const rows=(s,...prefix)=>read(s.getAll(range(...prefix)));
const leaseKey='automatic-runner';
let leaseOwner;
async function checkLease(t){
  if(leaseOwner)ensure((await get(t.meta,leaseKey))?.owner===leaseOwner,'本页任务已由另一页面接管。');
}
const versionConflict='其他页面更新了任务，请重新打开后继续。';

export const findTask=identity=>query(['autoTasks'],t=>get(t.autoTasks.index('identity'),identity));
export const listTasks=()=>query(['autoTasks'],async t=>
  (await read(t.autoTasks.getAll())).filter(task=>!task.deleted).sort((a,b)=>b.updatedAt-a.updatedAt));
export const taskData=id=>query(TASKS,async t=>{
  const task=await get(t.autoTasks,id);
  ensure(task && !task.deleted,'找不到本机任务。');
  return {task,cases:(await rows(t.autoCases,id)).sort((a,b)=>a.pos-b.pos)};
});
export const questions=(batchId)=>query(['questions'],async t=>
  (await read(t.questions.index('batch').getAll(batchId))).sort((a,b)=>a.pos-b.pos).map(r=>r.data));
export const questionFor=(row)=>query(['questions'],async t=>
  (await get(t.questions,[row.batchId,row.caseId])).data.question);

// Every checkpoint checks the same task revision, even with Web Locks.
// The write callback may await IDB operations only. No Python work here.
async function change(task,stores,patch,apply){
  if(leaseOwner)stores=[...stores,'meta'];
  return write([...new Set(['autoTasks',...stores])],async t=>{
    if(leaseOwner)await checkLease(t);
    const prev=await get(t.autoTasks,task.id);
    ensure(prev?.rev===task.rev,versionConflict);
    const extra=await apply?.(t,prev);
    const updated={...prev,...patch,...extra,rev:prev.rev+1,updatedAt:Date.now()};
    checkPrivacy(updated);
    t.autoTasks.put(updated);
    return updated;
  });
}
export const checkpoint=(task,patch)=>change(task,[],patch);
const subId=(id,purpose)=>id+(purpose==='learn'?'-L':'-E');
const putCase=(t,row)=>t.autoCases.put(row,[row.taskId,row.caseId]);
export const isStudy=row=>row.role==='learn';

export function createTask(task,entries){
  checkPrivacy({task,entries});
  unique(entries,x=>x.caseId,'自动任务题目');
  const now=Date.now();
  const groups=[];
  for(const purpose of ['learn','eval']){
    const group=entries.filter(e=>isStudy(e)===(purpose==='learn'));
    if(!group.length)continue;
    const batchId=subId(task.id,purpose);
    const batch={...task.meta,autoTask:task.id,batchId,purpose,mode:task.mode,enhanced:true,
      sourceType:new Set(group.map(e=>e.question.sourceType)).size===1?group[0].question.sourceType:'mixed',
      knowledgeVersion:task.k0,fingerprint:task.fingerprint,count:group.length,frozenCount:0,phase:'testing',
      rev:1,createdAt:now,updatedAt:now};
    checkBatch(batch);
    for(const e of group)checkQuestion(batch,e);
    groups.push({batch,entries:group.map(({caseId,question,family})=>({caseId,question,family})),
      lineage:group.map(e=>({groupVersion:task.groupVersion,groupKeys:e.groupKeys}))});
  }
  return write([...TASKS,'batches','questions','meta','knowledge','autoKnowledge','logs'],async t=>{
    if(leaseOwner)await checkLease(t);
    const existing=await get(t.autoTasks.index('identity'),task.identity);
    if(existing)return existing;
    ensure(await get(t.meta,LIVE)===task.k0,'知识已更新，请重新开始以锁定最新版本。');
    const prior=await families(t);
    for(const {batch,entries:part,lineage} of groups){
      if(batch.purpose==='learn')guardSplit('learn',part,prior);
      install(t,batch,part,lineage);
    }
    const created={...task,rev:1,createdAt:now,updatedAt:now,...(!task.learnCount&&{k1LockedAt:now})};
    t.autoTasks.add(created);
    entries.forEach(({question,groupKeys,...row},pos)=>{
      const batchId=subId(task.id,isStudy(row)?'learn':'eval');
      t.autoCases.add({...row,pos,batchId,taskId:task.id},[task.id,row.caseId]);
    });
    for(const item of await read(t.knowledge.getAll()))t.autoKnowledge.add(item,[task.id,0,item.id]);
    audit(t,{time:now,stage:'冻结自动任务分组和知识版本',count:entries.length,version:task.k0,batchId:task.id});
    return created;
  });
}

export function snapshot(task,revision=0){
  return query(['autoKnowledge'],t=>rows(t.autoKnowledge,task.id,revision));
}

export const baseKey=round=>round<=1?0:'base-'+round;
export const patchKey=round=>'patch-'+round;
const caseKey=row=>[row.taskId,row.caseId];
const sourceRef=row=>[row.batchId,row.caseId];
const primary=arm=>arm==='first'||arm==='on';
const trialKey=(row,arm)=>[row.taskId,arm,row.caseId];

async function freeze(t,row,arm,first){
  // Immutable stores use add (not put), including the explicit failure marker.
  if(!primary(arm)){
    t.autoPredictions.add(first,trialKey(row,arm));
    return;
  }
  const batch=await get(t.batches,row.batchId);
  const {batchId,caseId}=row;
  t.first.add({batchId,caseId,data:first});
  batch.frozenCount++;
  ensure(batch.frozenCount<=batch.count,'首答冻结数量异常');
  if(batch.frozenCount===batch.count)batch.phase='tested';
  t.batches.put({...batch,rev:batch.rev+1,updatedAt:Date.now()});
}
const blind=['batches','first','autoPredictions','autoCases','autoEvents'];
export function saveAttempt(task,row,question,arm,first,patch){
  checkPrediction(task.meta,question,first);
  checkPrivacy({row,first});
  return change(task,blind,patch,async t=>{
    ensure(isStudy(row)?!task.studyLocked:!task.evalLocked,'该组首答已锁定。');
    const old=await get(t.autoCases,caseKey(row));
    ensure(old && !old.arms?.[arm]?.frozen && old.batchId===row.batchId,'不能覆盖已冻结的预测。');
    const state=row.arms[arm];
    if(state.frozen)await freeze(t,row,arm,first);
    else t.autoEvents.add(first,[...trialKey(row,arm),state.attempts]);
    putCase(t,row);
  });
}
export function sealFailures(task,cases,patch){
  return change(task,blind,patch,async t=>{
    ensure(task.canExclude,'没有待排除的首答。');
    for(const row of cases){
      let changed=false;
      for(const [arm,state] of Object.entries(row.arms||{})){
        if(state.frozen)continue;
        const previous=await get(t.autoEvents,[...trialKey(row,arm),state.attempts]);
        ensure(previous?.error,'失败记录不完整，已停止锁定。');
        await freeze(t,row,arm,previous);
        state.frozen=state.excluded=changed=true;
      }
      if(changed)putCase(t,row);
    }
  });
}
const prediction=async(t,row,arm)=>primary(arm)?(await get(t.first,sourceRef(row)))?.data:
  get(t.autoPredictions,trialKey(row,arm));
export const loadPrediction=(row,arm)=>query(primary(arm)?['first']:['autoPredictions'],t=>prediction(t,row,arm));
// A prior receipt can only be located in the same task and case. It is
// never included in predict, the retrieval session, or another comparison arm.
export const priorFor=row=>row.previousReview==null?null:query(['autoEvents'],t=>
  get(t.autoEvents,[row.taskId,'review',row.caseId,row.previousReview]));
export const recordFor=row=>query(['autoAnswers'],t=>get(t.autoAnswers,caseKey(row)));

// No file contents, labels or scores are accessible to the blind passes.
// This join is used only on the completed side of each freeze barrier.
export function reviewedView(task,cases,{withQuestions=true}={}){
  return query(['autoTasks','questions','first','autoPredictions','autoAnswers'],async t=>{
    ensure((await get(t.autoTasks,task.id))?.rev===task.rev,versionConflict);
    const output=[];
    for(let index=0;index<cases.length;index+=32){
      const part=cases.slice(index,index+32);
      const data=await Promise.all(part.map(async row=>{
        const locked=isStudy(row)?task.studyLocked:task.evalLocked;
        const question=withQuestions?(await get(t.questions,sourceRef(row))).data.question:null;
        if(!locked)return {row,question};
        const [record,first,off,disabled]=await Promise.all([
          get(t.autoAnswers,caseKey(row)),prediction(t,row,isStudy(row)?'first':'on'),
          !isStudy(row)&&prediction(t,row,'off'),
          !isStudy(row)&&row.arms.disabled&&prediction(t,row,'disabled')
        ]);
        return {row,question,record,first:viewFirst(first),off:viewFirst(off),disabled:viewFirst(disabled)};
      }));
      output.push(...data);
    }
    return output;
  });
}

const sameSources=(a,b)=>JSON.stringify(references(a))===JSON.stringify(references(b));
// Restore an untouched predecessor (including a knowledge entry quarantined
// by this task's counterexample). If another contributor has since acted,
// drop only this task's references and preserve the later status and votes.
async function revoke(t,task,ids,stage,remove=false){
  const batchId=subId(task.id,'learn');
  const batch=await get(t.batches,batchId);
  const head=await get(t.meta,LIVE);
  if(!batch||!ids.size)return head;
  ensure(!batch.deleted&&batch.autoTask===task.id,'学习来源已被删除。');
  const drop=ref=>ref.batchId===batchId&&ids.has(ref.caseId);
  const changes=[];
  for(const item of await read(t.knowledge.getAll())){
    if(!references(item).some(drop)||!item.supportCount)continue;
    const next=subtract(item,drop);
    const before=await get(t.autoKnowledge,[task.id,'prior',item.id]);
    const owner=await get(t.versions,item.version);
    changes.push(before && owner?.batchId===batchId && sameSources(before,next) &&
      next.supportCount>0 && item.disabledReason!=='手动停用'?before:next);
  }
  const version=commitVersion(t,head,changes,stage,batchId);
  const revisedCases={...batch.revisedCases};
  for(const id of ids){
    revisedCases['#'+id]=version;
    if(!remove)t.reviews.delete([batchId,id]);
  }
  t.batches.put({...batch,rev:batch.rev+1,updatedAt:Date.now(),revisedCases,
    ...(remove&&{withdrawnCaseIds:[...ids]})});
  return version;
}

export function accept(task,changes,study,patch){
  checkPrivacy(changes);
  unique(changes,c=>c.row.caseId,'审核题目');
  const stores=['autoAnswers','autoCases','autoEvents',...(study?[...LEDGER_WRITE,'autoKnowledge']:[])];
  return change(task,stores,patch,async t=>{
    ensure(study?task.studyLocked:task.evalLocked,'对照或首答尚未全部锁定，无法收取答案。');
    const revised=new Set();
    for(const {row,answer} of changes){
      const key=caseKey(row),old=await get(t.autoAnswers,key);
      ensure(row.taskId===task.id && isStudy(row)===study && !row.arms?.first?.excluded &&
        (!answer || answer.caseId===row.caseId&&answer.reviewedByUser===true&&answer.ruleVersion===task.meta.ruleVersion),
        '答案题号、用途、首答或审核范围不匹配。');
      if(old){
        t.autoEvents.add(old,[task.id,'review',row.caseId,task.rev]);
        row.previousReview=task.rev;
        revised.add(row.caseId);
      }
      if(answer)t.autoAnswers.put({answer},key);
      else t.autoAnswers.delete(key);
      putCase(t,row);
    }
    if(!study)return;
    const head=await revoke(t,task,revised,'修订或撤回自动学习来源');
    if(!patch.round || patch.round===task.round)return {publishedVersion:head};
    // The first draft is derived strictly from K0. A later amendment uses
    // the then-live version minus only the replaced sources. Neither changes
    // the snapshot pair already used by the completed holdout.
    if(patch.round===1)return {baseVersion:task.k0};
    for(const item of await read(t.knowledge.getAll()))
      t.autoKnowledge.add(item,[task.id,baseKey(patch.round),item.id]);
    return {baseVersion:head};
  });
}

export function saveRecord(task,row,record,patch,items=[]){
  checkPrivacy({row,record,items});
  ensure(!items.length||isStudy(row)&&task.phase==='learning','评估阶段禁止修改知识。');
  const stores=['autoAnswers','autoCases',...(items.length?['autoKnowledge']:[])];
  return change(task,stores,patch,async t=>{
    const key=caseKey(row);
    const old=await get(t.autoAnswers,key);
    ensure(old?.answer && JSON.stringify(old.answer)===JSON.stringify(record.answer),
      '审核答案已改变，请重新打开任务。');
    putCase(t,row);
    t.autoAnswers.put(record,key);
    for(const item of items)t.autoKnowledge.put(item,[task.id,patchKey(task.round),item.id]);
  });
}

// A late, reviewed blind label can expose a regression after initial release.
// Withdraw only live witnesses belonging to the frozen K1 cohort. Newer
// amendments and unrelated manual updates do not belong to that comparison.
export function suspendRegression(task,cases,patch){
  const original=new Set(cases.filter(row=>isStudy(row)&&row.reviewed&&row.round===task.evalRound)
    .map(row=>row.caseId));
  return change(task,[...LEDGER_WRITE,'autoKnowledge'],patch,async t=>{
    ensure(task.evalLocked&&task.evalRound>0&&task.publishedRound>=task.evalRound,
      '对照的知识版本不完整。');
    const version=await revoke(t,task,original,'补交评估触发严重退化');
    return {publishedVersion:version,regressionDetected:true,held:true,
      holdReason:'补交评估触发严重退化，已暂停原对照所涉及的学习来源，保留后续独立修订。'};
  });
}

export function publish(task,patch){
  return change(task,[...LEDGER_WRITE,'autoAnswers','autoKnowledge','autoCases'],patch,async t=>{
    const batchId=subId(task.id,'learn'), batch=await get(t.batches,batchId);
    ensure(batch?.autoTask===task.id && !batch.deleted && batch.frozenCount===batch.count &&
      task.phase==='publishing' && task.round>task.publishedRound && !task.held,'不能提交该知识版本。');
    const head=await get(t.meta,LIVE);
    const draft=await rows(t.autoKnowledge,task.id,patchKey(task.round));
    // Never merge a stale decision with a concurrent edit. Independent
    // changes are retained. A collision holds the whole draft for review.
    if(head!==task.baseVersion&&draft.length){
      const ids=new Set(draft.map(k=>k.id));
      const senses=new Set(draft.filter(k=>k.trigger).map(k=>JSON.stringify([k.station,k.trigger])));
      const updates=await read(t.knowledge.index('version').getAll(IDBKeyRange.lowerBound(task.baseVersion,true)));
      if(updates.some(k=>ids.has(k.id)||senses.has(JSON.stringify([k.station,k.trigger]))))return {
        phase:'partial',held:true,holdReason:'其他操作已更改相同知识，已保留隔离副本，未覆盖当前版本。'
      };
    }
    const cases=await rows(t.autoCases,task.id);
    for(const row of cases){
      if(!isStudy(row)||row.round!==task.round||!row.reviewed)continue;
      const record=await get(t.autoAnswers,caseKey(row));
      checkDetails(batch,row.caseId,record);
      t.reviews.put({batchId,caseId:row.caseId,data:record});
    }
    const accepted=await validateAdmissions(t,batch,draft);
    for(const item of accepted){
      const old=await get(t.knowledge,item.id);
      const key=[task.id,'prior',item.id];
      if(old && !await get(t.autoKnowledge,key))t.autoKnowledge.add(old,key);
    }
    const version=commitVersion(t,head,accepted,'自动学习·审核通过',batchId);
    t.batches.put({...batch,phase:'done',rev:batch.rev+1,updatedAt:Date.now(),lastLearnedVersion:version});
    audit(t,{time:Date.now(),stage:'自动学习提交',batchId,version,count:accepted.length});
    return {publishedVersion:version,publishedRound:task.round};
  });
}

export function withdrawTask(task,cases,remove=false){
  const stores=[...LEDGER_WRITE,...TASKS,...DATA];
  return change(task,stores,{phase:'rolledBack',canExclude:false},async t=>{
    const ids=new Set(cases.filter(isStudy).map(r=>r.caseId));
    const version=await revoke(t,task,ids,remove?'删除自动任务':'回滚本次学习',true);
    if(remove){
      for(const purpose of ['learn','eval']){
        const batch=await get(t.batches,subId(task.id,purpose));
        if(batch)t.batches.put({...batch,rev:batch.rev+1,deleted:true,deletedAt:Date.now()});
      }
      for(const name of ['autoCases',...DATA])t[name].delete(range(task.id));
    }
    audit(t,{time:Date.now(),stage:remove?'删除自动任务':'回滚本次学习',batchId:task.id,version});
    return {rolledBackVersion:version,...(remove&&{deleted:true,identity:'deleted-'+task.id})};
  });
}

// Only used on engines without Web Locks. A crashed tab cannot leave the
// queue permanently occupied. Task revisions still fence every checkpoint.
export async function withLease(run){
  const key=leaseKey,owner=crypto.randomUUID();
  const renew=()=>write(['meta'],async t=>{
    const old=await get(t.meta,key);
    ensure(!old||old.owner===owner||old.expires<Date.now(),
      '另一页面正在处理任务。若该页面已关闭，请稍后从本机进度继续。');
    t.meta.put({owner,expires:Date.now()+120000},key);
  });
  await renew();
  leaseOwner=owner;
  const timer=setInterval(()=>renew().catch(()=>clearInterval(timer)),30000);
  try{return await run()}
  finally{
    clearInterval(timer);
    leaseOwner=undefined;
    await write(['meta'],async t=>{
      if((await get(t.meta,key))?.owner===owner)t.meta.delete(key);
    });
  }
}
