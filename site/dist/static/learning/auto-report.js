// Read-only joins. Reports can be recomputed from immutable predictions,
// independently reviewed labels and the version-pinned local judgements.
import * as queue from './auto-store.js?v=112';
import {catalogue} from './store.js?v=112';
import {references} from './backup.js';
import {assess} from './assessment.js?v=112';

const stages={answering:'独立作答',awaitingAnswers:'待提交学习答案',grading:'判题与纠错',learning:'暂存学习知识',
  evaluating:'独立对照',awaitingScores:'待提交评估答案',scoring:'独立评分',publishing:'写入知识',
  paused:'已暂停',failed:'执行中断',cancelled:'已取消',partial:'部分完成',done:'已完成',rolledBack:'已回滚'};
const resumable=['answering','grading','learning','evaluating','scoring','publishing','paused','failed','cancelled'];
export function summary(task){
  const {id:taskId,phase,rev,purpose,mode,pausedFrom,total,learnCount,validationCount,testCount,
    elapsedMs,updatedAt,createdAt,error,k0,k1,k1Hash,k1LockedAt,studyFrozenAt,evalFrozenAt,scored,
    publishedVersion,held,holdReason,rolledBackVersion,seed,groupVersion,historicalAssessment,toggle,
    regressionDetected,studyLocked,evalLocked,meta}=task;
  const finished=['done','partial'].includes(phase)&&!task.canExclude;
  const canSubmit=!!learnCount&&studyLocked&&(phase==='awaitingAnswers'||finished)&&!held;
  const canScore=evalLocked&&(phase==='awaitingScores'||finished);
  return {taskId,phase,rev,purpose,mode,pausedFrom,total,learnCount,validationCount,testCount,
    elapsedMs,updatedAt,createdAt,error:error||'',k0,k1,k1Hash,k1LockedAt,studyFrozenAt,evalFrozenAt,scored,
    publishedVersion,held:!!held,holdReason,rolledBackVersion,seed,groupVersion,historicalAssessment,toggle,
    studyLocked,evalLocked,regressionDetected,meta,fingerprint:task.fingerprint,ruleVersion:meta.ruleVersion,modelVersion:meta.modelVersion,
    warnings:[...task.warnings],canSubmit,canScore,canResume:resumable.includes(phase),
    canRetry:!!task.canExclude||finished&&!!task.retryFailures&&!held,canExclude:!!task.canExclude,
    canRollback:(task.publishedRound>0||!!task.held) && phase!=='rolledBack',
    stage:task.canExclude?'首答失败，待重试或排除':stages[phase],
    completed:task.completed||0,failed:task.failed||0,pending:task.pending||0};
}

function comparison(item){
  const {row,first:on,off,record,disabled}=item;
  const excluded=row.excluded || (!off?.error&&!on?.error&&(row.arms.off?.attempts>1||row.arms.on?.attempts>1)?
    '首答曾失败，重试结果仅供诊断':'');
  return {caseId:row.caseId,role:row.role,group:row.group,off,on,before:record?.before,
    after:record?.judgement,disabled,disabledScore:record?.disabled,excluded};
}
export function assessmentOf(task,views){
  if(!task.evalLocked)return {};
  const pairs=views.filter(v=>!queue.isStudy(v.row)).map(comparison);
  const toggle=task.purpose==='eval';
  const assessment=assess(pairs,toggle?'toggle':'delta');
  if(toggle||!task.toggle)return {assessment};
  const off=pairs.map(p=>({...p,off:p.disabled||p.off,before:p.disabled?p.disabledScore:p.before}));
  return {assessment,toggleAssessment:assess(off,'toggle')};
}
function knowledgeInfo(task,live){
  const byId=new Map(),counts={written:0,active:0,candidate:0,quarantine:0,withdrawn:0,disabled:0};
  for(const k of live){
    const refs=references(k).filter(s=>s.batchId===task.id+'-L');
    if(!refs.length)continue;
    if(!k.supportCount){counts.withdrawn++;continue}
    byId.set(k.id,k);
    counts.written++;
    counts[k.status]++;
  }
  return {byId,counts};
}
function outcome(view,task,outcomes,live){
  const {row,question,first,record}=view;
  const {answer,judgement,learning}=record||{};
  const study=queue.isStudy(row),arms=Object.values(row.arms);
  const frozen=study?!!row.arms.first?.frozen:!!row.arms.off?.frozen&&!!row.arms.on?.frozen;
  const degraded=arms.some(a=>a.fallback);
  const excluded=!!row.arms.first?.excluded;
  const failed=!!row.error||arms.some(a=>!a.frozen||a.excluded);
  const error=row.error||arms.find(a=>a.error)?.error||'';
  const entry={caseId:row.caseId,group:row.group,role:row.role,question,firstPrediction:first,
    answer,judgement,learning,failed,degraded,excluded,error,frozen,reviewRevision:row.reviewRevision||0,
    attempts:arms.reduce((sum,a)=>sum+a.attempts,0),retried:arms.some(a=>a.attempts>1),withdrawn:!!row.withdrawn};
  outcomes.calls+=arms.reduce((sum,a)=>sum+a.calls,0)+(learning?.callCount||0);
  outcomes.degraded+=Number(degraded);
  if(!study&&task.evalLocked)entry.comparison=comparison(view);
  if(!answer&&!excluded)outcomes.missing++;
  const units=judgement?.units||[];
  const conflict=judgement?.validation==='quarantine'||units.some(u=>u.quarantine);
  const waiting=judgement&&(['unmatched','insufficient','runtime'].includes(judgement.validation)||
    units.some(u=>u.waiting));
  if(study){
    for(const u of units){
      if(u.correction==='已自动纠正')outcomes.corrected++;
      if(u.eligible)outcomes.eligible++;
      if(u.quarantine)outcomes.conflict++;
      const items=(learning?.items||[]).map(k=>live.get(k.id)).filter(k=>k?.sources.some(s=>
        s.batchId===row.batchId&&s.caseId===row.caseId&&s.unitId===u.unitId));
      u.written=!!items.length;
      u.knowledgeIds=items.map(k=>k.id);
      u.effective=items.some(k=>k.status==='active');
      u.candidate=items.some(k=>k.status==='candidate');
    }
    let learned=false;
    for(const k of learning?.items||[]){
      const item=live.get(k.id);
      const owns=item&&references(item).some(s=>s.batchId===row.batchId&&s.caseId===row.caseId);
      k.liveStatus=owns?item.status:'disabled';
      k.supportCount=owns?item.supportCount:0;
      if(owns)learned=true;
    }
    if(learned)outcomes.learned++;
    if(learning?.reflection?.deferred)outcomes.deferred++;
    entry.learned=learned;
  }
  const disputed=learning?.items?.some(k=>k.liveStatus==='quarantine');
  const pending=failed||degraded||!answer||!judgement||conflict||waiting||disputed||!!row.excluded||
    !!learning?.reflection?.deferred||study&&task.held;
  entry.pending=!!pending;
  entry.status=excluded?'无首答 · 已排除':failed?'执行异常':!frozen?'待作答':row.withdrawn?'已撤回':
    degraded?'本地降级':!answer?'待答案':!judgement?'待判题':conflict||disputed?'存在局部冲突':
    waiting?'待核实':!study?row.excluded?'同源 · 仅诊断':'已评估':
    task.phase==='rolledBack'?'已回滚':task.held?'暂停启用':entry.learned?'已学习':
    learning?.items?.length?(task.publishedRound>=row.round?'未生效':'已暂存'):'已判题';
  return entry;
}

export async function detail(id){
  const {task,cases}=await queue.taskData(id);
  const views=await queue.reviewedView(task,cases);
  const summaryData=summary(task);
  const {counts:knowledge,byId}=knowledgeInfo(task,task.publishedRound?
    (await catalogue(-1,{indexOnly:true})).items:[]);
  const outcomes={corrected:0,eligible:0,conflict:0,missing:0,unreviewed:0,deferred:0,learned:0,calls:0,degraded:0};
  const entries=views.map(v=>outcome(v,task,outcomes,byId));
  const {warnings}=summaryData;
  if(task.holdReason)warnings.push(task.holdReason);
  if(task.regressionDetected)warnings.push('可在逐题记录筛选“对变错”，或回滚本次学习。');
  if(task.historicalAssessment)warnings.push('补交或修订学习答案后，保留原先锁定的对照结果，尚未验证新增变更。');
  if(entries.some(e=>e.retried))warnings.push('存在首答异常重试记录，重试的评估题不纳入严格对照。');
  if(outcomes.degraded)warnings.push('本机模型不可用或部分降级，相关预测不计入严格对照。');
  if(!task.testCount)warnings.push('尚未验证新题泛化能力。');
  const completed=entries.filter(e=>e.frozen).length;
  const failed=entries.filter(e=>e.failed).length;
  const pending=entries.filter(e=>e.pending&&!e.failed).length;
  return {...summaryData,entries,completed,failed,pending,knowledge,outcomes,...assessmentOf(task,views)};
}
