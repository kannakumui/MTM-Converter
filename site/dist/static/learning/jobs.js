// Durable phase boundaries. IDs and revisions, never row position, bind writes.
// No storage transaction is held open while Pyodide or the model is working.
import * as db from './store.js?v=112';
import {digest,ensure} from './backup.js';
import {compareResults,round,unavailable} from './report.js?v=112';
import {learnBatch} from './teach.js?v=112';

function checkVersions(job,meta) {
  const b=job.batch;
  const matches=(hash,model,pair,version)=>!!pair && !!version && hash===pair && model===version;
  const prior=(hash,model)=>matches(hash,model,meta.previousSettingsHash,meta.previousModelVersion);
  const current=(hash,model)=>matches(hash,model,meta.settingsHash,meta.modelVersion);
  const from=prior(b.settingsHash,b.modelVersion)?'1.8':
    matches(b.settingsHash,b.modelVersion,meta.legacySettingsHash,meta.legacyModelVersion)?'1.7':'';
  const via18=from==='1.7' && b.resumedFromVersion==='1.7' &&
    prior(b.continuedSettingsHash,b.continuedModelVersion);
  ensure((from || current(b.settingsHash,b.modelVersion||meta.modelVersion)) &&
    b.ruleHash===meta.ruleHash && b.ruleVersion===meta.ruleVersion &&
    (!b.resumedFromVersion || via18 || (b.resumedFromVersion===from &&
      current(b.continuedSettingsHash,b.continuedModelVersion))) &&
    (!b.intermediateSettingsHash || (from==='1.7' && prior(b.intermediateSettingsHash,b.intermediateModelVersion))),
    '规则或参数已变更，请恢复本批次的配置或以新批次重新测试。');
  if(from)job.continuation={resumedFromVersion:from,
    ...(via18?{intermediateSettingsHash:b.continuedSettingsHash,intermediateModelVersion:b.continuedModelVersion}:{}),
    continuedSettingsHash:meta.settingsHash,continuedModelVersion:meta.modelVersion};
}

export class Run {
  constructor(ctx) {
    Object.assign(this,ctx);
    this.started=performance.now();
    this.batch=null;
    this.version=-1;
  }
  get id(){return this.batch.batchId}
  stop(){return this.cancelled()||this.paused()}
  send(stage,done=0,total=this.batch?.count||0,failed=0,pending=0){
    this.progress({learning:true,stage,done,total,failed,pending,success:Math.max(0,done-failed-pending),
      elapsedMs:round(performance.now()-this.started),batchId:this.batch?.batchId||''});
  }
  async commit(patch,changes=[],items=[],log=null,version=undefined){
    this.batch=await db.saveBatch(this.id,this.batch.rev,{...this.continuation,...patch},changes,items,log,version);
  }
  async suspend(from) {
    const cancelled=this.cancelled();
    await this.commit({phase:'paused',pausedFrom:from,cancelled},[],[],{stage:cancelled?'取消':'暂停',from});
    return this.id;
  }
  async predict(question,enhanced){
    if(this.batch.mode==='embedded' && this.cachedModel===undefined){
      try{this.cachedModel=await this.modelAvailable(false)}
      catch{this.cachedModel=false}
    }
    return this.core('predict',{
      question,mode:this.batch.mode,enhanced,localFallback:this.cachedModel===false,evaluation:this.batch.purpose==='eval',
      batchId:this.id,version:this.version
    });
  }
  async gradeOne(question,firstPrediction,answer,amendment){
    if(firstPrediction.error&&!firstPrediction.rows?.length&&!firstPrediction.excluded?.length)return unavailable(question.caseId,firstPrediction.error);
    try{
      return await this.core('judge',{question,firstPrediction,answer:answer||null,amendment});
    }catch(err){
      return unavailable(question.caseId,err.message||'单题审核失败');
    }
  }
}

// New local derivation for a reviewed archive. Old predictions, verdicts and
// knowledge objects remain quarantined. This is explicitly outside blind scores.
async function recheck(job,body,meta){
  ensure(body.reviewed===true,'请先复核备份答案');
  const old=await db.loadBatch(body.batchId,{blind:true});
  ensure(old?.batch?.imported && old.batch.purpose==='learn' &&
    old.batch.ruleHash===meta.ruleHash && old.batch.ruleVersion===meta.ruleVersion,
    '只有规则相容的学习备份可以重新核验');
  const stamp=await digest([old.batch.batchId,old.batch.fingerprint,meta.settingsHash]);
  const text=JSON.stringify({schema:'mtm-learning-questions/1',batchId:'R-'+stamp.slice(0,16),
    cases:old.entries.map(e=>e.question)});
  return start(job,{text,format:'json',purpose:'learn',mode:'local',enhanced:false},meta,old.batch.batchId);
}

async function recheckAnswers(job){
  ensure(job.batch.frozenCount===job.batch.count && job.batch.recheckedFrom &&
    job.batch.purpose==='learn' && !job.batch.imported,'请先完成本机复算');
  if(job.stop())return job.suspend('recheck');
  const old=await db.loadBatch(job.batch.recheckedFrom);
  ensure(old?.batch?.imported && old.batch.purpose==='learn' &&
    old.batch.ruleHash===job.batch.ruleHash,'来源备份已改变，不能采用其中的答案');
  const patches=[];
  for(const entry of old.entries){
    if(!entry.answer)continue;
    // Reparse even if the outer import validated. Preserve the original rule
    // version so a mismatched reference can never be relabelled as compatible.
    const {ruleVersion,reviewedByUser,...answer}=entry.answer;
    const doc=await job.core('parse',{kind:'answers',format:'json',reviewed:true,batchId:job.id,
      text:JSON.stringify({schema:'mtm-learning-answers/1',batchId:job.id,ruleVersion,reviewedByUser,cases:[answer]})});
    patches.push({caseId:entry.caseId,answer:{...doc.cases[0],ruleVersion,reviewedByUser:true},judgement:null});
  }
  await job.commit({phase:'grading',pausedFrom:'',cancelled:false},patches,[],
    {stage:'复核备份答案',source:job.batch.recheckedFrom,count:patches.length});
  return grade(job);
}

// Keep failed snapshots immutable too. Only a technical failure before any
// answer reveal may start a separate, explicitly labelled retry of that subset.
async function retryFailed(job,meta){
  const b=job.batch;
  ensure(b.phase==='tested' && !b.recheckedFrom,'仅可在揭晓答案前重试异常题');
  const {entries}=await db.loadBatch(b.batchId,{blind:true});
  const cases=entries.filter(e=>e.firstPrediction?.error).map(e=>e.question);
  ensure(cases.length,'没有需要重试的运行异常');
  const stamp=await digest([b.batchId,b.fingerprint,b.rev,meta.settingsHash]);
  const text=JSON.stringify({schema:'mtm-learning-questions/1',batchId:'T-'+stamp.slice(0,16),cases});
  return start(job,{text,format:'json',purpose:b.purpose,mode:b.mode,enhanced:b.enhanced},meta,'',b.batchId);
}

async function start(job,body,meta,recheckedFrom='',retryOf='') {
  // A retry of a failed legacy subset is a fresh batch under current settings.
  job.continuation=undefined;
  job.send('导入测试题');
  ensure(['learn','eval'].includes(body.purpose||'learn') &&
    ['local','embedded'].includes(body.mode||'local'),'测试仅支持本机模式');
  const doc=await job.core('parse',{kind:'questions',text:body.text,format:body.format||'auto',
    sourceType:body.sourceType||'synthetic'});
  const sources=new Set(doc.cases.map(q=>q.sourceType));
  const batch={
    ...meta,recheckedFrom,retryOf,batchId:doc.batchId,sourceType:sources.size===1?doc.cases[0].sourceType:'mixed',
    purpose:body.purpose||'learn',mode:body.mode||'local',enhanced:body.enhanced!==false,
    fingerprint:doc.fingerprint,count:doc.cases.length,completed:0,failed:0,pending:0
  };
  const entries=doc.cases.map((question,i)=>({question,caseId:question.caseId,family:doc.families[i]}));
  ensure(!job.cancelled(),'已取消，尚未创建批次。');
  job.batch=(await db.createBatch(batch,entries)).batch;
  // An imported identical document opens the existing frozen round.
  if(job.batch.phase!=='ready')return job.id;
  checkVersions(job,meta);
  return test(job);
}

async function test(job){
  // No access to the review store. A crash only costs the in-flight question.
  const {entries,frozenIds}=await db.pendingQuestions(job.id);
  let done=frozenIds.length, failed=job.batch.failed||0, pending=job.batch.pending||0;
  await job.commit({phase:'testing',cancelled:false,pausedFrom:''});
  job.send('独立测试',done,job.batch.count,failed,pending);
  for(const {caseId,question} of entries){
    if(job.stop())return job.suspend('testing');
    let first;
    const start=performance.now();
    try{
      first=await job.predict(question,job.batch.enhanced);
    } catch(err){
      // Only this item is isolated; an invalid model result can never teach.
      const {ruleHash,ruleVersion,mode,enhanced}=job.batch;
      const settingsHash=job.continuation?.continuedSettingsHash || job.batch.settingsHash;
      const modelVersion=job.continuation?.continuedModelVersion || job.batch.modelVersion;
      first={ruleHash,ruleVersion,settingsHash,mode,modelVersion,enhanced,
        caseId,sourceText:question.sourceText,sourceType:question.sourceType,station:question.station,
        knowledgeVersion:job.version,segments:question.segments,rows:[],semanticActions:[],excluded:[],
        status:'运行异常',error:err.message,elapsedMs:round(performance.now()-start),trace:[],callCount:0};
    }
    if(first.cancelled || job.cancelled())return job.suspend('testing');
    done++;
    if(first.error)failed++;
    else if(first.rows.some(r=>r.outputState==='已阻断'))pending++;
    const latest=job.batch.knowledgeVersion===job.version?{}:{variedVersions:true};
    await job.commit({completed:done,failed,pending,...latest},[{caseId,firstPrediction:first}],[],
      {stage:'独立测试',caseId,elapsedMs:first.elapsedMs,callCount:first.callCount,version:job.version},job.version);
    job.send('冻结首答',done,job.batch.count,failed,pending);
  }
  if(job.batch.recheckedFrom){
    await job.commit({phase:'grading',pausedFrom:'recheck',cancelled:false},[],[],{stage:'备份复算完成',done,failed});
    return recheckAnswers(job);
  }
  await job.commit({phase:'tested',cancelled:false},[],[],{stage:'首答完成',done,failed});
  return job.id;
}

async function accept(job,body){
  ensure(['tested','done'].includes(job.batch.phase)&&job.batch.frozenCount===job.batch.count,
    '请先完成整批独立测试');
  job.send('对齐参考答案');
  const doc=await job.core('parse',{kind:'answers',text:body.text,batchId:job.id,
    format:body.format||'auto',reviewed:body.reviewed===true});
  const {entries}=await db.loadBatch(job.id);
  const byId=new Map(entries.map(e=>[e.caseId,e]));
  const patches=[];
  for(const a of doc.cases){
    const entry=byId.get(a.caseId);
    ensure(entry,'题号 '+a.caseId+' 不在本批次，请在预览中修改');
    const answer={...a,ruleVersion:doc.ruleVersion,reviewedByUser:true};
    if(entry.answer && body.replace===true){
      if(JSON.stringify(answer)!==JSON.stringify(entry.answer))patches.push({caseId:a.caseId,answer});
    }else if(entry.answer){
      ensure(JSON.stringify(answer)===JSON.stringify(entry.answer),
        '题号 '+a.caseId+' 已有审核答案。请仅补交缺失的题目。');
    }else patches.push({caseId:a.caseId,answer,judgement:null});
  }
  if(!patches.length)return job.id;
  if(job.stop())return job.id;
  if(body.replace===true)return revise(job,patches,'修改审核答案');
  await job.commit({phase:'grading',cancelled:false,latestCompare:null,comparison:null},patches,[],
    {stage:'导入审核答案',count:patches.length,ruleVersion:doc.ruleVersion});
  return grade(job);
}

async function revise(job,patches,stage){
  if(!patches.length)return job.id;
  job.batch=await db.reviseReviews(job.batch,patches,job.version,stage);
  job.version=await job.sync();
  return grade(job);
}

async function grade(job){
  const {entries}=await db.loadBatch(job.id);
  let done=0,failed=0,pending=0;
  job.send('判题与纠错');
  for(const e of entries){
    if(job.stop())return job.suspend('grading');
    if(!e.judgement){
      const start=performance.now();
      const judgement=job.prechecked?.get(e.caseId)??await job.gradeOne(e.question,e.firstPrediction,e.answer);
      if(job.cancelled())return job.suspend('grading');
      const gradingMs=round(performance.now()-start);
      const patch={caseId:e.caseId,judgement,gradingMs};
      await job.commit({phase:'grading'},[patch],[],
        {stage:'判题与纠错',caseId:e.caseId,gradingMs,validation:judgement.validation});
      Object.assign(e,patch);
    }
    const j=e.judgement;
    if(j.validation==='runtime')failed++;
    else if(j.verdict!=='正确')pending++;
    job.send('判题与纠错',++done,entries.length,failed,pending);
  }
  const holdout=job.batch.purpose==='eval';
  await job.commit({phase:holdout?'done':'graded',...(holdout?{rejudging:false}:{}),failed,pending,completed:done,pausedFrom:''},
    [],[],{stage:holdout?'独立评估完成':'确定性判题完成',failed,pending});
  return holdout?job.id:learnBatch(job);
}

function trialFor(entry,id) {
  return entry.trials?.find(t=>t.runId===id);
}
function reason(off,on){
  if(!off || !on || off.error || on.error)return '运行异常，未纳入对照';
  if(off.enhanced || !on.enhanced || ['settingsHash','ruleHash','modelVersion','mode','knowledgeVersion']
     .some(k=>off[k]!==on[k]))return '条件不一致';
  return '';
}

async function compare(job,continuing=false) {
  ensure(job.batch.purpose==='eval' && job.batch.frozenCount===job.batch.count &&
    (continuing || job.batch.phase==='done'),'仅已完成判题的独立评估集可执行对照');
  const previous=job.batch.comparison;
  const settingsHash=job.continuation?.continuedSettingsHash || job.batch.settingsHash;
  const current=previous && previous.version===job.version && previous.settingsHash===settingsHash;
  if(!continuing && current && job.batch.latestCompare) return job.id;
  const comparison=continuing && current ? previous :
    {id:crypto.randomUUID(),version:job.version,settingsHash,startedAt:Date.now()};
  const runId=comparison.id;
  await job.commit({phase:'testing',comparison,pausedFrom:'compare',cancelled:false},
    [],[],{stage:'开始独立对照',runId,version:job.version},job.version);

  // Both arms run from a read transaction that does NOT include 'reviews'.
  // Never reuse Workspace's exact-result cache or replay a first prediction.
  const {entries}=await db.loadBatch(job.id,{blind:true});
  const count=entries.length*2;
  let done=0,failed=0;
  for(const entry of entries){
    const {caseId,question}=entry;
    const trials=entry.trials||[];
    let pair=trialFor(entry,runId);
    if(!pair){pair={runId};trials.push(pair)}
    for(const arm of ['off','on']){
      if(job.stop())return job.suspend('compare');
      const stage=arm==='off'?'独立对照 · 关闭增强':'独立对照 · 启用增强';
      job.send(stage,done,count,failed);
      if(!pair[arm]){
        const prediction=await job.predict(question,arm==='on');
        if(prediction.cancelled || job.cancelled())return job.suspend('compare');
        pair[arm]=prediction;
        await job.commit({},[{caseId,trials}],[],{stage,runId,caseId,
          elapsedMs:prediction.elapsedMs,callCount:prediction.callCount},job.version);
      }
      if(pair[arm].error)failed++;
      job.send(stage,++done,count,failed);
    }
  }
  // Only after the complete pair of passes has been frozen may we read answers.
  const complete=await db.loadBatch(job.id);
  let scored=0;
  for(const e of complete.entries){
    if(job.stop())return job.suspend('compare');
    const {caseId,question,answer}=e;
    e.evaluations??=[];
    if(!e.evaluations.some(x=>x.runId===runId)){
      const {off,on}=trialFor(e,runId);
      const excluded=reason(off,on);
      const pair=excluded?{runId,excluded}:{
        runId,off:await job.gradeOne(question,off,answer),on:await job.gradeOne(question,on,answer)
      };
      e.evaluations.push(pair);
      await job.commit({},[{caseId,evaluations:e.evaluations}],[],null,job.version);
    }
    job.send('对照判题',++scored,complete.entries.length);
  }
  const latestCompare={...compareResults(complete.entries,runId),runId,version:job.version,settingsHash};
  await job.commit({phase:'done',latestCompare,pausedFrom:''},[],[],
    {stage:'对照完成',...latestCompare},job.version);
  return job.id;
}

export async function run(path,body,ctx){
  const job=new Run(ctx);
  job.version=await job.sync();
  const meta=await job.core('meta',{});
  if(path==='start')return start(job,body,meta);
  if(path==='recheck')return recheck(job,body,meta);
  // Reopen only the identity / revisions. No answer lookup on test resume.
  job.batch=(await db.listBatches()).find(b=>b.batchId===body.batchId);
  ensure(job.batch && !job.batch.imported && !job.batch.sharedId,'未找到可运行批次，备份和共享复核记录仅供核对。');
  // Match the whole previous settings/model pair computed from the current
  // rulebook, defaults and profiles. No retagging of frozen old predictions.
  const reviseOnly=path==='regrade'||path==='removeAnswer'||body.replace===true||job.batch.rejudging;
  if(reviseOnly){
    ensure(job.batch.ruleHash===meta.ruleHash&&job.batch.ruleVersion===meta.ruleVersion,'规则已变化，无法复算历史答案。');
  }else checkVersions(job,meta);
  if(path==='regrade'||path==='removeAnswer'){
    const removing=path==='removeAnswer';
    ensure(job.batch.phase==='done'&&(!removing||body.caseId),'当前批次尚未结束。');
    const {entries}=await db.loadBatch(job.id);
    const patches=[];
    for(const [index,e] of entries.entries()){
      if(!e.answer?.reviewedByUser || body.caseId&&e.caseId!==body.caseId || job.batch.withdrawnCaseIds?.includes(e.caseId))continue;
      if(!removing&&['1.11','1.12'].includes(e.judgement?.revision)&&!e.learning?.error){
        if(e.judgement.validation==='verified')continue;
        job.send('复核未解决单元',index,entries.length);
        if(job.stop())return job.id;
        const checked=await job.gradeOne(e.question,e.firstPrediction,e.answer);
        const stable=j=>JSON.stringify({...j,units:j.units?.map(({knowledgeIds,written,effective,...s})=>s)});
        if(stable(checked)===stable(e.judgement))continue;
        if(checked.validation==='runtime')throw Error(checked.reason);
        job.prechecked??=new Map();
        job.prechecked.set(e.caseId,checked);
      }
      patches.push({caseId:e.caseId,answer:removing?null:e.answer});
    }
    return revise(job,patches,removing?'撤销本题答案':'重新判题');
  }
  if(path==='retry')return retryFailed(job,meta);
  if(path==='grade')return accept(job,body);
  if(path==='compare')return compare(job);
  if(path==='reflect'){
    ensure(job.batch.phase==='done','请先完成判题');
    return learnBatch(job,true);
  }
  const from=job.batch.pausedFrom||job.batch.phase;
  if(from==='compare')return compare(job,true);
  if(['ready','testing'].includes(from))return test(job);
  if(from==='recheck')return recheckAnswers(job);
  if(from==='grading')return grade(job);
  if(['learning','graded','reflect'].includes(from))return learnBatch(job,from==='reflect');
  return job.id;
}

export function viewFirst(p){
  if(!p)return null;
  const {rows,segments,semanticActions,trace,elapsedMs,callCount,mode,status,error,
    modelVersion,ruleVersion,knowledgeVersion,enhanced,fingerprint,runtime}=p;
  return {
    caseId:p.caseId,sourceText:p.sourceText,settingsHash:p.settingsHash,ruleHash:p.ruleHash,
    analysisRevision:p.analysisRevision,fallback:p.fallback,
    rows:(rows||[]).map(({standardDescription,code,candidates,outputState,quantity,reviewReason,eligible,finalCode,
      frequency,codingUnit,semanticActionIds,ruleIds,parameters,parameterSources})=>
      ({standardDescription,code,candidates,outputState,quantity,reviewReason,eligible,finalCode,frequency,
        codingUnit:{unitId:codingUnit?.unitId,decision:codingUnit?.decision,basis:codingUnit?.basis},semanticActionIds,ruleIds,parameters,parameterSources})),
    semanticActions:(semanticActions||[]).map(({eventId,actionId,hand,originalVerb,object,objectName,executionStatus})=>
      ({eventId:eventId||actionId,hand,originalVerb,object,objectName,executionStatus})),
    trace,elapsedMs,callCount,mode,status,error,modelVersion,ruleVersion,knowledgeVersion,
    enhanced,fingerprint,runtime,events:semanticActions?.length,segments:segments?.length};
}
