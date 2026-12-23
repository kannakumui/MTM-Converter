// Runs inside the existing serial engine worker. The only model handle belongs
// to that worker. The UI receives compact views, never the internal request.
import * as store from './store.js?v=112';
import {ensure,checkPrivacy,digest} from './backup.js';
import {report,totals} from './report.js?v=112';
import {run,viewFirst} from './jobs.js?v=112';
import {applyShared} from './apply.js?v=112';

export async function track(report){
  const run=crypto.randomUUID().slice(0,8);
  report.conversionId=run;
  await store.trackUsage(report.hits,run);
}
let seen=-1;
export function invalidate(){seen=-1}
export async function sync(core) {
  const delta=await store.catalogue(seen,{indexOnly:true});
  if(seen!==delta.version || delta.reset){
    await core('sync',delta);
    seen=delta.version;
  }
  return seen;
}
export const archiveOld=data=>store.migrate(data);

function viewKnowledge(items,meta) {
  return items.map(k=>k.ruleHash===meta.ruleHash?k:
    {...k,status:'quarantine',disabledReason:'规则版本不同，仅保留为历史资料'});
}

function viewEntry(e){
  const {caseId,question,answer,judgement,learning,error}=e;
  const trial=e.trials?.at(-1);
  return {caseId,question,firstPrediction:viewFirst(e.firstPrediction),answer,
    judgement,learning,error,
    comparison:trial?{off:viewFirst(trial.off),on:viewFirst(trial.on),runId:trial.runId}:null};
}
async function detail(batchId,core) {
  const list=await store.listBatches();
  const saved=list.find(b=>b.batchId===batchId);
  const blind=!!saved && !saved.imported && (saved.frozenCount<saved.count || saved.pausedFrom==='compare');
  const data=await store.loadBatch(batchId,{blind});
  ensure(data,'未找到该批次');
  const {batch,entries}=data;
  const meta=await core('meta',{});
  const index=await store.catalogue(-1,{indexOnly:true});
  const current=viewKnowledge(index.items,meta);
  const knowledge=totals(current);
  const byId=new Map(current.map(k=>[k.id,k]));
  for(const e of entries){
    if(batch.imported||!e.learning)continue;
    for(const k of e.learning.items||[]){
      const live=byId.get(k.id);
      k.liveStatus=live?.status||'disabled';
      k.supportCount=live?.supportCount||0;
    }
    for(const u of e.judgement?.units||[]){
      const owned=(e.learning.items||[]).filter(k=>byId.get(k.id)?.sources.some(r=>r.batchId===batchId&&
        r.caseId===e.caseId&&r.unitId===u.unitId)&&byId.get(k.id).supportCount);
      u.knowledgeIds=owned.map(k=>k.id);
      u.written=owned.length>0;
      u.effective=owned.some(k=>k.liveStatus==='active');
      u.candidate=owned.some(k=>k.liveStatus==='candidate');
    }
  }
  const summary=report(batch,entries,knowledge);
  if(batch.purpose==='learn' && !batch.imported && batch.phase==='done'){
    const compatible=list.find(b=>b.purpose==='eval' && b.phase==='done' && !b.imported &&
      b.latestCompare?.paired && b.latestCompare.version===index.version &&
      (b.latestCompare.settingsHash||b.settingsHash)===meta.settingsHash && b.mode===batch.mode);
    summary.evaluation=compatible?.latestCompare||null;
  }
  summary.recheckable=!!batch.imported && batch.purpose==='learn' && batch.ruleHash===meta.ruleHash &&
    batch.ruleVersion===meta.ruleVersion && entries.some(e=>e.answer?.reviewedByUser);
  if(batch.imported && batch.ruleHash!==meta.ruleHash)batch.ruleConflict=true;
  return {batch,entries:entries.map(viewEntry),report:summary};
}

function previewWarnings(doc,body,entries) {
  const messages=[];
  if(body.batchId && body.batchId!==doc.batchId)messages.push('批次不符，应为 '+body.batchId);
  const received=new Set(), valid=new Set(entries.map(e=>e.caseId));
  for(const row of doc.cases){
    if(received.has(row.caseId))messages.push('题号重复 '+row.caseId);
    received.add(row.caseId);
    if(body.kind==='answers' && !valid.has(row.caseId))messages.push('题号不在本批次 '+row.caseId);
  }
  const missing=entries.filter(e=>!e.answer&&!received.has(e.caseId));
  if(missing.length)messages.push(missing.length+' 道题缺答案，可稍后补充');
  return messages;
}
async function frozenEntries(body){
  let entries=[];
  if(body.kind==='answers'){
    const data=body.batchId?await store.loadBatch(body.batchId):null;
    ensure(data && !data.batch.imported && ['tested','done'].includes(data.batch.phase)
      && data.batch.frozenCount===data.batch.count,'请先完成本批次的独立测试');
    entries=data.entries;
  }
  return entries;
}
async function promptFile(core,path,body,entries){
  entries??=await frozenEntries(body);
  if(path==='template'){
    const caseIds=entries.filter(e=>!e.answer).map(e=>e.caseId);
    if(entries.length && !caseIds.length)caseIds.push(...entries.map(e=>e.caseId));
    return core('template',{kind:body.kind,batchId:body.batchId||'',format:body.format||'json',caseIds});
  }
  const doc=await core('preview',{...body,reviewed:false});
  return {...doc,warnings:previewWarnings(doc,body,entries)};
}

async function exportData(kind) {
  if(kind==='jsonl'){
    const rows=await store.trainingEntries();
    const text=rows.map(({batchId,caseId,question,firstPrediction,answer,judgement})=>
      JSON.stringify({schema:'mtm-learning-case/1',batchId,caseId,sourceType:question.sourceType,
        question,firstPrediction,answer,validation:judgement.validation,reviewedByUser:true})).join('\n');
    ensure(text,'暂无已核实且允许用于学习的案例');
    return {text:text+'\n'};
  }
  return {text:JSON.stringify(await store.backup(kind))};
}
async function restoreData(core,text){
  let doc;
  try{doc=JSON.parse(text.replace(/^\uFEFF/,''))}catch{throw Error('备份应为完整的 JSON 文件')}
  checkPrivacy(doc);
  const meta=await core('meta',{});
  // Check the portable question and answer schemas again; the store also checks
  // graph integrity. Imported knowledge stays in the isolated archive.
  ensure(Array.isArray(doc?.batches),'无效的学习备份');
  for(const b of doc.batches){
    ensure(Array.isArray(b?.entries)&&b.batch?.batchId,'缺少备份题目');
    const batchId=b.batch.batchId;
    const normalized=await core('parse',{kind:'questions',format:'json',
      text:JSON.stringify({schema:'mtm-learning-questions/1',batchId,cases:b.entries.map(e=>e.question)})});
    ensure(normalized.cases.length===b.entries.length,'备份题量不符');
    for(const e of b.entries){
      if(!e.answer)continue;
      const {reviewedByUser,ruleVersion,...answer}=e.answer;
      await core('parse',{kind:'answers',format:'json',batchId,reviewed:reviewedByUser,
        text:JSON.stringify({schema:'mtm-learning-answers/1',batchId,ruleVersion,
          reviewedByUser,cases:[answer]})});
    }
  }
  return store.restore(doc,meta.ruleVersion,meta.ruleHash);
}

export async function handle(path,body,ctx){
  const core=ctx.core;
  if(path.startsWith('auto')){
    const {handleAuto}=await import('./auto-run.js?v=112');
    return handleAuto(path,body,{...ctx,invalidate,sync:()=>sync(core)});
  }
  if(body.format==='bank' && ['preview','start','grade','bankExport'].includes(path)){
    const kind=path==='start'?'questions':path==='grade'?'answers':body.kind;
    ensure(['questions','answers'].includes(kind),'请先指定题目或答案。');
    // Enforce the same gate for preview, re-export and commit. Never read
    // the answer file until every original prediction has been frozen.
    const entries=await frozenEntries({...body,kind});
    const {prepare}=await import('../bank/bridge.mjs?v=112');
    const adapted=await prepare(path,body,entries,core,digest);
    if(path==='bankExport')return adapted;
    body=adapted.request;
    if(path==='preview'){
      const doc=await promptFile(core,path,body,entries);
      return {...doc,bankText:adapted.bankText,unitCount:adapted.unitCount,
        warnings:[...doc.warnings,...adapted.warnings]};
    }
  }
  switch(path){
    case 'sharedApply':return applyShared(body,{...ctx,sync:()=>sync(core),invalidate});
    case 'overview':{
      const [batches,index,meta]=await Promise.all([store.listBatches(),store.catalogue(),core('meta',{})]);
      const items=viewKnowledge(index.items.concat(index.archived),meta);
      const held=batches.find(b=>b.purpose==='eval' && !b.imported && b.phase==='done' &&
        b.latestCompare?.paired && b.latestCompare.version===index.version &&
        (b.latestCompare.settingsHash||b.settingsHash)===meta.settingsHash);
      return {batches,ruleVersion:meta.ruleVersion,version:index.version,counts:totals(items),
        evaluation:held?.latestCompare||null};
    }
    case 'template':case 'preview':return promptFile(core,path,body);
    case 'batch':return detail(body.batchId,core);
    case 'catalogue':{
      const {version,versions,items,archived}=await store.catalogue();
      const meta=await core('meta',{});
      const q=String(body.query||'').trim().toLocaleLowerCase();
      const found=viewKnowledge(items.concat(archived),meta).filter(k=>
        (!body.status || k.status===body.status) && (!body.kind || k.kind===body.kind)
        && (!body.sourceType || k.sourceType===body.sourceType) &&
        (!q || [k.id,k.hint,k.evidence,k.scope,k.reason,k.trigger,k.concept,k.exclude,
          ...(k.sources||[]).flatMap(s=>[s.batchId,s.caseId,s.scenarioGroup])].join(' ').toLocaleLowerCase().includes(q))
      ).sort((a,b)=>b.version-a.version||b.updatedAt-a.updatedAt||a.id.localeCompare(b.id));
      const size=Math.min(100,Math.max(1,Math.floor(body.size)||12)), first=Math.max(0,body.page|0)*size;
      const page=found.slice(first,first+size);
      const usages=await store.usageOf(page.map(k=>k.id));
      return {version,versions,total:found.length,items:page.map((k,i)=>({...k,usage:k.imported?[]:usages[i]}))};
    }
    case 'disable':await store.disableKnowledge(body.id);break;
    case 'rollback':await store.rollback(body.version);break;
    case 'delete':await store.deleteBatch(body.batchId);break;
    case 'backup':return exportData(body.kind||'all');
    case 'restore':return restoreData(core,body.text);
    case 'start':case 'retry':case 'recheck':case 'resume':case 'grade':case 'regrade':case 'removeAnswer':case 'compare':case 'reflect':{
      const id=await run(path,body,{...ctx,sync:()=>sync(core)});
      return detail(id,core);
    }
    default:throw Error('无法识别学习操作');
  }
  return {};
}
