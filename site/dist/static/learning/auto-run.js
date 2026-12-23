// The engine worker owns a single model and a single, request-local index.
// This runner only swaps the index between immutable snapshots. It never
// calls the ordinary conversion cache, usage tracker, sharing API or network.
import * as queue from './auto-store.js?v=112';
import {Run} from './jobs.js?v=112';
import {ensure,digest} from './backup.js';
import {round,unavailable} from './report.js?v=112';
import {brief,eligible,regress} from './teach.js?v=112';
import {start,parseAnswers,checkVersion} from './auto-input.js?v=112';
import {assessmentOf,detail,summary} from './auto-report.js?v=112';

const {isStudy}=queue;
const idle=new Set(['done','partial','awaitingAnswers','awaitingScores','rolledBack']);
const interrupted=['paused','cancelled','failed'];
const message=(err,fallback)=>typeof err?.message==='string'&&err.message.length<500&&
  !/Traceback|File "|Bearer |sk-/.test(err.message)&&/[\u4e00-\u9fff]/.test(err.message)?err.message:fallback;
const severeReason='独立评估触发预设退化条件，已保留本次学习副本，未自动启用。';

class Automatic extends Run {
  constructor(ctx,task,cases){
    super(ctx);
    this.task=task;
    this.cases=cases;
    this.clock=performance.now();
    this.activeMs=task.elapsedMs;
    this.study=cases.filter(isStudy);
    this.holdout=cases.filter(row=>!isStudy(row));
    this.batch={batchId:this.study[0]?.batchId,mode:task.mode};
  }
  async localWitness({batchId,caseId}){
    const row={taskId:this.task.id,batchId,caseId};
    const record=await queue.recordFor(row);
    if(!record?.answer?.reviewedByUser || record.judgement?.validation!=='verified')return;
    return {...record,question:await queue.questionFor(row)};
  }
  elapsed(){return round(this.activeMs+performance.now()-this.clock)}
  async update(patch){
    this.task=await queue.checkpoint(this.task,{...patch,elapsedMs:this.elapsed()});
  }
  send(stage,done,total,failed=0,pending=0){
    const now=performance.now();
    if(this.lastStage!==stage){this.currentSince=now;this.stageStart=done}
    if(this.lastStage===stage&&done<total&&now-this.lastSent<125)return;
    const rate=done-this.stageStart;
    const etaMs=rate>=2?round((now-this.currentSince)*(total-done)/rate):null;
    this.lastStage=stage;this.lastSent=now;
    this.progress({learning:true,stage,batchId:this.task.id,done,total,failed,pending,etaMs,
      elapsedMs:this.elapsed(),success:Math.max(0,done-failed-pending)});
  }
  async project(items,version,reset=true){
    this.invalidate();
    await this.core('sync',{version,items,reset});
    this.version=version;
  }
  async predictOne(row,arm,enhanced){
    const question=await queue.questionFor(row);
    const start=performance.now();
    if(this.task.mode==='embedded'&&this.cachedModel===undefined){
      try{this.cachedModel=await this.modelAvailable(false)}catch{this.cachedModel=false}
    }
    if(this.stop())return false;
    let first;
    try{
      first=await this.core('predict',{question,batchId:row.batchId,version:this.version,
        mode:this.task.mode,enhanced,localFallback:this.cachedModel===false,evaluation:!isStudy(row),
        excludeFamilies:row.excludeFamilies||[]});
    }catch(e){
      const {ruleHash,ruleVersion,settingsHash,modelVersion,analysisRevision}=this.task.meta;
      first={ruleHash,ruleVersion,settingsHash,modelVersion,analysisRevision,mode:this.task.mode,
        enhanced,caseId:row.caseId,sourceText:question.sourceText,station:question.station,
        sourceType:question.sourceType,segments:question.segments,rows:[],trace:[],callCount:0,
        excluded:[],semanticActions:[],knowledgeVersion:this.version,elapsedMs:round(performance.now()-start),
        status:'运行异常',error:message(e,'首次预测遇到运行异常')};
    }
    if(first.cancelled||this.cancelled())return false;
    const prior=row.arms[arm];
    // Model fallback is identifiable and never comparable. Preserve usable
    // deterministic rows for the existing per-unit local replay policy.
    const frozen=!first.error || !!(first.fallback && (first.rows?.length||first.excluded?.length));
    row.arms[arm]={frozen,error:first.error||'',fallback:!!first.fallback,
      attempts:(prior?.attempts||0)+1,calls:(prior?.calls||0)+(first.callCount||0),
      elapsedMs:round((prior?.elapsedMs||0)+(first.elapsedMs||0))};
    this.task=await queue.saveAttempt(this.task,row,question,arm,first,{elapsedMs:this.elapsed()});
    return true;
  }
  async predictions(study,retry=false){
    const task=this.task;
    const rows=study?this.study:this.holdout;
    const baseline=await queue.snapshot(task);
    const delta=study||!task.evalRound?[]:await queue.snapshot(task,queue.patchKey(task.evalRound));
    const toggleOnly=task.purpose==='eval';
    const empty=!baseline.some(k=>k.status==='active'&&k.ruleHash===task.meta.ruleHash);
    const extra=!study&&task.toggle&&!toggleOnly&&!empty;
    const arms=study?['first']:extra?['off','on','disabled']:['off','on'];
    const stages={first:'独立作答',off:toggleOnly?'独立评估 · 关闭增强':'独立评估 · 学习前',
      on:toggleOnly?'独立评估 · 启用增强':'独立评估 · 学习后',disabled:'附加对照 · 关闭增强'};
    let failed=0,done=0;
    for(const arm of arms){
      if(this.stop())return false;
      const enhanced=arm!=='disabled' && !(arm==='off'&&(toggleOnly||empty&&task.toggle));
      const version=arm==='on'?task.k1:task.k0;
      await this.project(arm==='on'?[...baseline,...delta.map(k=>({...k,version}))]:baseline,version);
      for(const row of rows){
        if(this.stop())return false;
        let state=row.arms[arm];
        if(!state?.frozen){
          const max=retry?2+(state?.attempts||0):2;
          while(!state?.frozen&&(state?.attempts||0)<max){
            this.send(stages[arm],done,rows.length*arms.length,failed);
            if(!await this.predictOne(row,arm,enhanced))return false;
            state=row.arms[arm];
            if(this.stop())return false;
          }
        }
        if(!state?.frozen)failed++;
        this.send(stages[arm],++done,rows.length*arms.length,failed);
      }
    }
    await this.update(failed?{phase:'partial',canExclude:true,failedArm:study?'first':'evaluation'}:this.freezePatch(study));
    return true;
  }
  freezePatch(study){
    return {canExclude:false,failedArm:'',...(study?
      {phase:'awaitingAnswers',studyLocked:true,studyFrozenAt:Date.now()}:
      {phase:'awaitingScores',evalLocked:true,evalFrozenAt:Date.now()})};
  }
  async receive(study,body){
    const task=this.task;
    const skip=study?body.skipLearning===true:body.skipEvaluation===true;
    ensure(!skip || !body.text,'暂不提交时不能附带答案。');
    const changes=skip?[]:await parseAnswers(body,task,this.cases,study,this);
    if(!changes.length && (study?task.round>0:task.scored))return;
    const next=study?task.round+1:task.round;
    for(const {row,answer} of changes){
      Object.assign(row,{reviewed:!!answer,round:next,graded:false,learned:false,scoreReady:false,
        withdrawn:false,reviewRevision:(row.reviewRevision||0)+1,reviewHash:await digest(answer),error:''});
    }
    if(this.stop())return;
    this.task=await queue.accept(task,changes,study,{round:next,phase:study?'grading':'scoring',
      error:'',elapsedMs:this.elapsed(),...(study&&task.evalLocked?{historicalAssessment:true}:{})});
  }
  async retryFailures(){
    // Re-run derived work only. No failed/revealed first prediction is ever
    // regenerated, even when a retry spans both grading and holdout scoring.
    const retryScoring=this.holdout.some(r=>r.reviewed&&r.error);
    const changes=[];
    for(const row of this.study){
      if(!row.error||!row.reviewed)continue;
      const {answer}=await queue.recordFor(row);
      Object.assign(row,{round:this.task.round+1,graded:false,learned:false,error:''});
      changes.push({row,answer});
    }
    ensure(changes.length||retryScoring,'没有待重试的执行异常。');
    if(changes.length){
      this.task=await queue.accept(this.task,changes,true,{phase:'grading',round:this.task.round+1,
        historicalAssessment:this.task.evalLocked,retryScoring});
    }else await this.update({phase:'scoring',retryScoring});
  }
  async grade(){
    const rows=this.study.filter(r=>r.round===this.task.round&&r.reviewed);
    let done=0,failed=0,pending=0;
    for(const row of rows){
      if(this.stop())return false;
      if(!row.graded){
        this.send('判题与局部纠错',done,rows.length,failed,pending);
        const start=performance.now();
        const question=await queue.questionFor(row);
        const record=await queue.recordFor(row);
        const first=await queue.loadPrediction(row,'first');
        const previous=await queue.priorFor(row);
        const judgement=await this.gradeOne(question,first,record.answer,previous?.judgement||null);
        if(this.cancelled())return false;
        record.judgement=judgement;
        record.gradingMs=round(performance.now()-start);
        row.graded=true;
        row.error=judgement.validation==='runtime'?'本题判题失败':'';
        row.eligible=!!eligible(record);
        row.pending=!row.eligible||judgement.units?.some(u=>u.quarantine||u.waiting)||false;
        this.task=await queue.saveRecord(this.task,row,record,{elapsedMs:this.elapsed()});
      }
      if(row.error)failed++;
      else if(row.pending)pending++;
      this.send('判题与局部纠错',++done,rows.length,failed,pending);
    }
    await this.update({phase:'learning'});
    return true;
  }
  async learn(){
    const task=this.task;
    const rows=this.study.filter(r=>r.round===task.round&&r.reviewed&&r.eligible);
    const base=await queue.snapshot(task,queue.baseKey(task.round));
    const delta=await queue.snapshot(task,queue.patchKey(task.round));
    const before=new Map(base.map(k=>[k.id,k]));
    for(const k of delta)before.set(k.id,k);
    await this.project([...before.values()],task.baseVersion+1);
    const groups=new Set(this.study.filter(r=>r.reflected).map(r=>r.reflected));
    const changed=new Map(delta.map(k=>[k.id,k]));
    let done=0,failed=0;
    for(const row of rows){
      if(this.stop())return false;
      this.send('核验证据与暂存知识',done,rows.length,failed);
      if(!row.learned){
        const record=await queue.recordFor(row),question=await queue.questionFor(row);
        const firstPrediction=await queue.loadPrediction(row,'first');
        const {answer,judgement}=record;
        const start=performance.now(),key=judgement.reflectionKey;
        const grouped=!!key&&groups.has(key);
        if(key&&!grouped&&this.available===undefined){
          try{this.available=await this.modelAvailable(false)}catch{this.available=false}
        }
        let items=[],reflection=null;
        try{
          const result=await this.core('learn',{question,firstPrediction,answer,judgement,
            purpose:'learn',batchId:row.batchId,available:!!this.available,grouped});
          if(result.cancelled||this.cancelled())return false;
          reflection=result.reflection;
          if(key&&reflection?.callCount){groups.add(key);row.reflected=key}
          items=await regress(this,row.caseId,result.items);
        }catch(e){
          if(this.cancelled())return false;
          row.error=message(e,'本题学习未通过安全校验。');
        }
        if(this.cancelled())return false;
        row.learned=true;
        row.pending||=!!reflection?.deferred||items.some(k=>k.status==='quarantine');
        record.learning={items:items.map(brief),knowledgeIds:items.map(k=>k.id),reflection,
          callCount:reflection?.callCount||0,error:row.error,elapsedMs:round(performance.now()-start)};
        this.task=await queue.saveRecord(this.task,row,record,{elapsedMs:this.elapsed()},items);
        if(items.length){
          await this.project(items,this.version,false);
          for(const item of items)changed.set(item.id,item);
        }
      }
      if(row.error)failed++;
      this.send('核验证据与暂存知识',++done,rows.length,failed);
    }
    const version=task.baseVersion+(changed.size?1:0);
    const evalRun=this.holdout.length&&!task.evalLocked;
    const frozen=task.evalLocked?{}:{k1:version,evalRound:task.round,k1LockedAt:Date.now(),
      k1Hash:await digest([task.baseVersion,[...changed].sort(([a],[b])=>a.localeCompare(b))])};
    await this.update({...frozen,phase:evalRun?'evaluating':task.retryScoring?'scoring':'publishing'});
    return true;
  }
  async score(){
    ensure(this.task.evalLocked,'对照未完全冻结，无法评分。');
    const rows=this.holdout.filter(row=>row.reviewed);
    let done=0,failed=0;
    for(const row of rows){
      if(this.stop())return false;
      this.send('独立对照评分',done,rows.length,failed);
      if(!row.scoreReady||this.task.retryScoring&&row.error){
        row.error='';
        const record=await queue.recordFor(row),question=await queue.questionFor(row);
        const previous=await queue.priorFor(row);
        for(const [arm,field] of [['off','before'],['on','judgement'],['disabled','disabled']]){
          if(!row.arms[arm])continue;
          const first=await queue.loadPrediction(row,arm);
          record[field]=first?.error?unavailable(row.caseId,first.error):
            await this.gradeOne(question,first,record.answer,previous?.[field]||null);
          if(this.cancelled())return false;
          if(!first?.error && record[field].validation==='runtime')row.error='本题对照评分失败';
        }
        row.scoreReady=true;
        row.pending=!!(row.excluded||record.judgement?.units?.some(u=>u.quarantine||u.waiting));
        this.task=await queue.saveRecord(this.task,row,record,{elapsedMs:this.elapsed()});
      }
      if(row.error)failed++;
      this.send('独立对照评分',++done,rows.length,failed);
    }
    const pairs=await queue.reviewedView(this.task,this.holdout,{withQuestions:false});
    const {assessment}=assessmentOf(this.task,pairs);
    const severe=assessment?.kind==='delta'&&assessment.severe;
    const patch={phase:'publishing',scored:true,retryScoring:false};
    if(severe && this.task.round>this.task.publishedRound)Object.assign(patch,{held:true,holdReason:severeReason});
    if(severe && this.task.publishedRound && !this.task.held){
      this.task=await queue.suspendRegression(this.task,this.study,{...patch,elapsedMs:this.elapsed()});
      this.invalidate();
    }else await this.update(patch);
    return true;
  }
  async publish(){
    this.send('核对审核范围与知识版本',0,1);
    const task=this.task;
    const failed=this.cases.filter(r=>r.error||Object.values(r.arms).some(a=>a.excluded)).length;
    const pending=this.cases.filter(r=>!r.reviewed||r.pending||Object.values(r.arms).some(a=>a.fallback)).length;
    const patch={phase:task.held||pending||failed?'partial':'done',elapsedMs:this.elapsed(),finishedAt:Date.now(),
      completed:this.cases.length,failed,pending,retryFailures:this.cases.some(r=>r.error&&r.reviewed)};
    if(task.round>task.publishedRound&&!task.held){
      this.task=await queue.publish(task,patch);
      this.invalidate();
      if(this.version<0)await this.sync();
    }else await this.update(patch);
    this.send('任务已保存',1,1);
  }
  async run(path,body){
    const task=this.task,flags=summary(task);
    if(path==='autoResume'){
      ensure(flags.canResume,'本任务当前没有可继续的步骤。');
      if(interrupted.includes(task.phase))await this.update({phase:task.pausedFrom,error:'',pausedFrom:''});
    }else if(path==='autoGrade'||path==='autoScore'){
      const study=path==='autoGrade';
      ensure(study?flags.canSubmit:flags.canScore,'首答或对照未冻结，暂不能接收本分区答案。');
      await this.receive(study,body);
    }else if(path==='autoRetry'&&!task.canExclude){
      ensure(flags.canRetry,'没有可重试的执行异常。');
      await this.retryFailures();
    }else if(path==='autoRetry'||path==='autoExclude'){
      ensure(task.canExclude,'首答已锁定，无法重新作答。');
      const study=task.failedArm==='first';
      if(path==='autoExclude'){
        this.task=await queue.sealFailures(task,this.cases,this.freezePatch(study));
      }else{
        await this.update({phase:study?'answering':'evaluating',canExclude:false});
        this.retry=true;
      }
    }else if(path==='autoWithdraw'){
      const row=this.study.find(r=>r.caseId===body.caseId);
      ensure(row?.reviewed && flags.canSubmit,'只能撤回已审核的学习题。');
      Object.assign(row,{reviewed:false,withdrawn:true,eligible:false,graded:false,learned:false,
        reflected:'',error:'',reviewRevision:row.reviewRevision+1,reviewHash:''});
      this.task=await queue.accept(task,[{row,answer:null}],true,{phase:'partial',historicalAssessment:task.evalLocked});
      this.invalidate();
    }
    while(!idle.has(this.task.phase)){
      if(this.stop())break;
      const phase=this.task.phase;
      if(phase==='answering'||phase==='evaluating'){
        if(!await this.predictions(phase==='answering',this.retry))break;
      }else if(phase==='grading'){
        if(!await this.grade())break;
      }else if(phase==='learning'){
        if(!await this.learn())break;
      }else if(phase==='scoring'){
        if(!await this.score())break;
      }else if(phase==='publishing')await this.publish();
      else throw Error('任务当前不可运行，请从已保存的进度继续。');
    }
    if(!idle.has(this.task.phase)){
      await this.update({phase:this.cancelled()?'cancelled':'paused',pausedFrom:this.task.phase});
    }
  }
}

async function execute(path,body,ctx){
  let id=body.taskId;
  if(path==='autoStart'){
    const begun=await start(body,ctx);
    id=begun.id;
    if(begun.rev>1)return detail(id);
  }
  const {task,cases}=await queue.taskData(id);
  ensure(body.rev==null||body.rev===task.rev,'本机任务已更新，请刷新后继续。');
  if(path==='autoDelete'||path==='autoRollback'){
    const remove=path==='autoDelete';
    ensure(remove||summary(task).canRollback,'没有可回滚的学习来源。');
    await queue.withdrawTask(task,cases,remove);
    ctx.invalidate();
    return remove?{taskId:id,deleted:true}:detail(id);
  }
  const job=new Automatic(ctx,task,cases);
  try{
    await checkVersion(task,ctx);
    await job.run(path,body);
  }catch(e){
    if(!idle.has(job.task.phase)&&!interrupted.includes(job.task.phase)){
      await job.update({pausedFrom:job.task.phase,phase:'failed',
        error:message(e,'任务中断。请检查浏览器本地存储后继续。')});
    }else throw e;
  }finally{
    // Also on failure or cancellation: the next operation must never see
    // the unpublished working copy. The caller reloads the committed head.
    if(job.version>=0){ctx.invalidate();await ctx.sync()}
  }
  return detail(id);
}

const mutations=['autoStart','autoGrade','autoScore','autoRetry','autoExclude','autoResume',
  'autoWithdraw','autoDelete','autoRollback'];
export async function handleAuto(path,body,ctx){
  if(path==='autoList')return {tasks:(await queue.listTasks()).map(summary)};
  if(path==='autoTask')return detail(body.taskId);
  ensure(mutations.includes(path),'未知自动任务操作。');
  const key='mtm-converter:automatic-study';
  if(globalThis.navigator?.locks?.request){
    return navigator.locks.request(key,{ifAvailable:true},lock=>{
      ensure(lock,'另一标签页正在处理自动任务，请等待它完成或先暂停。');
      return execute(path,body,ctx);
    });
  }
  return queue.withLease(()=>execute(path,body,ctx));
}
