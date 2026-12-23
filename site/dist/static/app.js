import {adapt,capture as input,changed,inspectSource,markReplacement,readOrdinary,restoreFormat,setCuts,wireInput} from './source-input.js';
import {showBoundaries} from './source-view.js';
import {initWorkbench,showPage,showSource,setWorkbench} from './workbench.js';
import {tracking,previewSheet,provisionalBlob} from './conversion.js';
import {daily, summarize} from './daily.js';
import {dailyBlob} from './daily-export.js';
import {mountCorrections} from './corrections.js';
import {revise,checkpoint,clearUndo,logEdit,flushed,wireUndo} from './changes.js';
import { historyPanel, remember, referenceNotes } from './history.js';
import { startProgress, resetProgress } from './progress.js';
import { openHub } from './hub.js';
import { openCorpus } from './corpus.js';
import {preferenceNotice} from './worker-api.js';
import { $, state, api, icon, mountIcons, alertUser, openPanel, closePanel, saveBlob, toast } from './common.js';
import { inputs, renderRows, wireResults } from './results.js';
import { editAction, mergeActions, splitAction, deleteAction } from './editor.js';
import { openSettings } from './settings.js';
import { recordAnalysis, renderAnalysis, savedAnalysis } from './diagnostics.js';

const example = {
  station:'ST01 组件装配', format:'text',
  text:[
    '1.1 右手从料盘中取出零件，将其放入夹具并松手。',
    '1.2 左手拿起垫片，放到定位销上。',
    '1.3 目视检查垫片是否到位。',
    '2.1 按下启动按钮。',
    '2.2 等待设备加工完成。',
    '2.3 手部被遮挡，疑似取出成品。'
  ].join('\n\n')
};
const workspaceKey='mtm-converter:workspace:1';
let controller, saveTimer, jobId, runningInput,historyTimer;
let study, opening=false, connection='';
const defaultMode='工序动作描述';
const different=()=>!!state.legacyResult||!!state.knowledgeChanged || changed(state.lastInput);
const usableModel=()=>state.config?.model?.configured && state.config.model.enabled;

function save() {
  clearTimeout(saveTimer);
  if (!state.config) return;
  try {
    localStorage.setItem(workspaceKey,JSON.stringify({
      dailyVersion:'2.0',referenceNotes:referenceNotes(),jobId,input:input(),segments:state.segments,inputs:state.rows.map(r=>r.input),selected:state.selected,
      analysis:savedAnalysis(), edited:state.edited,example:state.example,lastInput:state.lastInput,resultMode:state.resultMode
    }));
  } catch {
    alertUser('无法在浏览器保存当前进度，请导出结果。');
  }
}
function reflect() {
  const value=$('source').value;
  const video=$('input-mode').value==='视频观察记录';
  $('input-mode').title=video?'按观察到的动作审核，保留遮挡与未完成等不确定信息':'按工序步骤理解，无需补写“已完成”';
  $('source').placeholder=$('format').value==='bank'?'从 Excel 粘贴「题号、题目」两列，或导入 01-题目。':video?'粘贴视频观察记录，请保留遮挡、未完成等信息。':'直接粘贴动作描述，无需断句。也可拖入 Excel、CSV、TXT 或 JSON。';
  $('demo-label').hidden=!state.example;
  $('source').classList.toggle('bank',$('format').value==='bank');
  $('source').classList.toggle('json',$('format').value==='json');
  $('source-count').textContent=value.length.toLocaleString('zh-CN')+' 字符';
  $('copy-source').disabled=!value;
  $('repeat').disabled=$('force-ai').disabled=state.busy||!value.trim();
  $('clear').disabled=state.busy || !value && !state.rows.length && !state.excluded.length && !state.analysis;
  if(runningInput){
    // The in-flight snapshot is immutable. Editing here prepares the next
    // conversion. It cannot change, restart or lose the current model job.
    $('outdated').hidden=value===runningInput.text;
    $('outdated').textContent='原文已编辑，本次仍按启动时的内容分析。';
    return;
  }
  const stale=different();
  if(stale)$('retry').hidden=true;
  $('outdated').hidden=!stale || (!state.rows.length && !state.excluded.length && !state.analysis);
  renderAnalysis(stale);
  $('outdated').textContent=state.legacyResult?'历史原文和编辑已保留。请重新转换以应用新版断句。':state.knowledgeChanged?'知识版本已变化，请重新转换。':'输入已更改，当前表格仍为上次结果。请重新转换以更新。';
  $('run').disabled=state.busy || (!value.trim() && !needsSetup());
}

function fill(data, isExample=false) {
  resetProgress();
  state.example=isExample;
  $('source').value=data.text;
  $('source').setSelectionRange(0,0);
  $('source').scrollTop=0;
  $('station').value=data.station;
  restoreFormat(data);
  setMode(state.mode);
  $('input-mode').value=data.inputMode==='视频观察记录'?data.inputMode:defaultMode;
  reflect();
}

const needsSetup=()=>false;
function updateEndpoint() {
  $('settings-external').textContent=state.config.model.configured?'已保留 · 停用':'已停用';
}
function setMode() {
  state.mode='local';
  $('mode-note').textContent='本机词库匹配 · 优先采用个人纠正';
  $('run').disabled=state.busy||!$('source').value.trim();
  updateEndpoint();
  setWorkbench({mode:'local'});
}
function showConfig(config) {
  const previous=state.config?.model;
  if(!previous || ['baseUrl','protocol','model','enabled'].some(k=>previous[k]!==config.model[k])) $('use-examples').checked=false;
  $('retry').hidden=true;
  state.config=config;
  setMode();
  $('rules-status').innerHTML=icon('book')+'<span></span>';
  $('rules-status').lastElementChild.textContent='规则库';
  $('rules-status').title='MTM-UAS v'+config.rules.版本;
  updateEngine();
}

function updateEngine() {
  $('engine').textContent=state.config.engine;
}

function pending(value) {
  state.busy=value;
  // Keep live progress and its cancellation control reachable during work.
  $('workspace').setAttribute('aria-busy',String(value&&!controller));
  $('table-wrap').setAttribute('aria-busy',String(value));
  document.querySelectorAll('.source-options,#detail,.tools,#dialog-content,#model-help,#review-bar').forEach(el=>{el.inert=value;});
  $('source').readOnly=!!value&&!runningInput;
  $('copy-source').disabled=!$('source').value;
  $('filters').inert=!!value&&!runningInput;
  $('retry').disabled=value;
  $('close-dialog').disabled=value;
  $('run').disabled=value;
  for(const id of ['example','paste','file','history','nav-learning','nav-settings'])$(id).disabled=value;
  document.querySelector('[data-action=import]').disabled=value;
  setWorkbench({busy:!!controller,hasRows:!!state.rows.length,mode:state.mode});
  if(!value) reflect();
}

function showResults(result, index=0) {
  if(result.segments) state.segments=result.segments;
  state.sourceMap=result.sourceMap||null;
  $('source-detail').hidden=!state.sourceMap;
  if(result.inputStats&&state.analysis)state.analysis.diagnostics.input=result.inputStats;
  if(result.inputStats?.cache==='history'&&!result.sourceMap&&state.lastInput?.format!=='json'){
    state.legacyResult=true;
  }else if(result.sourceMap||!state.segments.length||result.mode&&result.mode!=='recode')state.legacyResult=false;
  if(result.mode) state.resultMode=result.mode;
  const pendingLinks=new Set(result.unmapped||[]);
  state.unlinked=(result.semanticActions||[]).filter(e=>pendingLinks.has(e.actionId));
  state.events=result.semanticActions||[];
  state.objects=result.objects||{};
  state.objectStates=result.objectStates||{};
  const byId=new Map(state.events.map(e=>[e.actionId,e]));
  state.matches=result.matches||{};
  state.unmatchedSpans=result.unmatchedSpans||{};
  state.bpsVersion=result.bpsVersion||state.config.bpsVersion;
  state.rows=result.rows;
  state.sheetRevision=result.sheetRevision;
  setWorkbench({hasRows:!!state.rows.length});
  for(const row of state.rows) row.industrial=(row.semanticActionIds||[]).map(id=>byId.get(id)).filter(Boolean);
  state.learning=result.learning ?? result.diagnostics?.learning ?? null;
  state.timing=result.timing;
  state.excluded=result.excluded||[];
  state.version=result.version;
  state.selected=index;
  state.warnings=result.warnings||[];
  renderRows();
  reflect();
  updateEngine();
  $('notice').hidden=true;
  if(state.unlinked.length)state.warnings.push(state.unlinked.length+' 项事件未关联计码行，请在分析详情中核实是否遗漏或已附带。');
  if(result.notice)alertUser(result.notice);
  else if(state.unlinked.length) alertUser(state.unlinked.length+' 个事件待核对，可在转换详情中查看分析依据。');
  else if(state.rows.length && (result.inputStats||result.diagnostics?.input)?.unresolvedIds?.length)
    alertUser('部分原文还没有可靠的计码去向，可在「转换详情 → 断句与原文定位」中查看并局部重析。');
  else if(result.diagnostics?.partialFallback) alertUser('部分片段未取得模型结果，已保留本地候选，请人工核实。');
  save();
}

function storeEdits(){
  clearTimeout(historyTimer);
  clearTimeout(saveTimer);
  saveTimer=setTimeout(save,350);
  historyTimer=setTimeout(storeSheet,420);
}
function storeSheet(){
  clearTimeout(historyTimer);historyTimer=null;
  return remember(jobId,state.lastInput||input());
}
function flushLocal(){
  if(historyTimer)storeSheet();
  save();
}
async function reopen(entry){
  if(entry.dailyVersion==='2.0'){
    const restored=await api('daily/reopen',{inputs:entry.inputs,segments:entry.segments});
    restored.sourceMap=entry.sourceMap||null;
    restored.rows.forEach((row,i)=>{
      const data=entry.referenceNotes?.[i];
      if(!data)return;
      const {builtin,exactEdits,unitOnly,correctionAnchor,parameterSources,memory}=data;
      Object.assign(row,{builtin,exactEdits,unitOnly,correctionAnchor,parameterSources,memory,originalEvidence:data.originalEvidence,projected:true});
      if(builtin){
        row.codingUnit={decision:builtin.match==='exact'?'内置同句':'相似结构',basis:builtin.review};
        row.ruleIds=row.input.ruleHints;
        if(row.input.noCount)row.supportReason=builtin.review;
      }
    });
    return daily(restored,false);
  }
  const out=await api('recode',{inputs:entry.inputs,segments:entry.segments,sourceInput:wireInput(entry.lastInput||entry.input)});
  out.mode='recode';
  return daily(out,false);
}
async function recode(list,index,edited=true,approve=false,saveExample=null,kind='edit'){
  if(state.busy)return;
  try{
    if(approve)kind='confirm';
    const before=checkpoint();
    if($('panel').open)closePanel();
    let hints;
    if(edited&&['insert','merge','split'].includes(kind)){
      const count=kind==='split'?list.length-before.rows.length+1:1;
      const narrow=list.slice(index,index+count).map(({sourceText,standardDescription,station,hand})=>
        ({sourceText,standardDescription,station,hand}));
      pending(true);
      try{hints=await api('daily/edit',narrow)}
      catch{hints=narrow.map(()=>({notice:'局部复算不可用，已保留可编辑建议'}))}
      finally{pending(false)}
    }
    revise(list,index,kind,edited,hints);
    jobId??=crypto.randomUUID();
    storeEdits();
    if(edited)logEdit(before,index,kind);
    else toast('已按当前参数重新编码');
    const target=$('result-rows').children[state.selected];
    if(target&&!target.hidden&&kind!=='edit')target.scrollIntoView({block:'nearest'});
  }catch(err){alertUser(err)}
}

function canOverwrite(){
  return !state.edited || !state.rows.length || confirm('重新转换会覆盖已编辑的结果。是否继续？');
}

async function convert(isExample=false, fallback=false,retry=false,localOnce=false,forceSemantic=false,refresh=false,boundary=null) {
  if(controller)return;
  if(study?.autoBusy())return alertUser('本机正在自动学习。可继续编辑原文，暂停或完成学习后再转换。');
  if(!isExample&&!fallback&&!localOnce&&needsSetup())return settings('model',state.mode);
  if(state.busy || !state.config || (!boundary&&!canOverwrite())) return;
  if(historyTimer)storeSheet();
  if(isExample) fill(example,true);
  if(fallback && (!state.analysis || different())) return alertUser('输入已更改，请重新分析。');
  let data=input();
  if(!data.text.trim()) return alertUser('请先填写动作描述。');
  try{
    const format=inspectSource(data);
    if(format==='table'){
      pending(true);
      try{
        const imported=await readOrdinary({text:data.text},pending);
        if(!imported)return;
        fill({...data,...imported,explicit:false,cuts:{}});
        data=input();
      }finally{pending(false)}
    }else if(format!==data.format){
      $('format').value=format;
      data=input();
    }
  }catch(error){showSource(true);alertUser(error);return}
  const mode='local';
  controller=new AbortController();
  runningInput=mode==='embedded'&&!isExample?data:null;
  $('notice').hidden=true;
  const started=performance.now();
  showSource(false,true);
  $('model-help').hidden=true;
  $('retry').hidden=true;
  if(!retry)$('table-wrap').scrollTo(0,0);
  const progress=startProgress(controller,mode);
  const track=tracking(started,progress,retry);
  let committed=false;
  pending(true);
  try {
    await flushed();
    const result=await api('convert',{...wireInput(data),mode,useExamples:false,forceSemantic:false,refresh},
      {signal:controller.signal,progress:track.show});
    if(controller.signal.aborted||result.diagnostics?.cancelled){
      progress.finish(result.diagnostics);
      renderRows();
      return;
    }
    $('run').disabled=$('progress-cancel').disabled=true;
    const prior=state.lastInput;
    state.lastInput=data;
    try{await daily(result)}
    catch(error){state.lastInput=prior;throw error}
    const renderStart=performance.now();
    recordAnalysis(result,false);
    state.knowledgeChanged=false;
    state.lastInput=data;
    runningInput=null;
    state.edited=!!boundary;
    if(!boundary){
      clearUndo();
      jobId=state.example?null:crypto.randomUUID();
    }
    showResults(result,boundary?.selected||0);
    if(boundary)logEdit(boundary,state.selected,'boundary');
    track.mark(result.rows);
    remember(jobId,data);
    if(!document.hidden) await new Promise(resolve=>{
      const timeout=setTimeout(resolve,150);
      requestAnimationFrame(()=>{clearTimeout(timeout);resolve();});
    });
    const d=result.diagnostics;
    d.timings={...d.timings,render:Number((performance.now()-renderStart).toFixed(2))};
    const elapsed=track.finish(result);
    committed=true;
    progress.finish(d);
    $('model-help').hidden=true;
  } catch (error) {
    progress.finish(null,error.message);
    if(controller.signal.aborted || error.name==='AbortError'){
      if($('results-page').hidden)toast('已停止等待转换，原结果保留');
    }else{
      if(['ai','hybrid'].includes(mode)){connection='上次请求异常';updateEndpoint();}
      if($('results-page').hidden || $('progress-error').hidden)alertUser(error);
    }
    renderRows();
  } finally {
    if(!committed&&boundary)setCuts(boundary.lastInput?.cuts||{});
    runningInput=null;
    track.close(committed);
    if(committed && $('results-page').hidden && $('notice').hidden)toast(state.performance?.partial?'部分转换完成，请查看结果':'转换完成，可查看结果');
    controller=null;
    pending(false);
  }
}

function settings(tab='embedded',activateAI=false) {
  openSettings(tab, async (config,key)=>{
    closePanel();
    if(key==='model')connection='';
    showConfig(config);
    if(key==='model') {
      $('use-examples').checked=false;
      if(!usableModel()&&['ai','hybrid'].includes(state.mode))setMode('local');
      if(activateAI && usableModel()) setMode(activateAI===true?'ai':activateAI);
    }
    if(key==='cases/delete') $('use-examples').checked=false;
    if(!['model','cases/delete'].includes(key) && state.rows.length) await recode(inputs(),state.selected,false);
    else toast('设置已保存');
    const warning=preferenceNotice();
    if(warning) alertUser(new Error(warning));
  });
}

async function importFile(file) {
  if(!file || state.busy) return;
  if(!/\.(json|txt|csv|xlsx)$/i.test(file.name)) return alertUser('请导入 Excel、CSV、TXT 或 JSON。');
  if(file.size>64_000_003) return alertUser('文件过大，请按工站分组导入。');
  if(!state.example && $('source').value.trim() && !confirm('用文件内容替换当前输入？转换前保留已有结果。')) return;
  const button=document.querySelector('[data-action=import]');
  pending(true);
  button.lastChild.textContent='导入中…';
  try {
    const ext=file.name.split('.').pop().toLowerCase();
    if(ext==='xlsx' && file.size>12000000)return alertUser('Excel 文件过大，请分批导入。');
    const structured=['xlsx','csv'].includes(ext);
    const table=structured?await readOrdinary({ext,buffer:await file.arrayBuffer()},pending):null;
    if(structured&&!table)return;
    const text=table?.text??await file.text();
    const format=table?.format||(ext==='json'?'json':'text');
    inspectSource({text,format});
    const sheet=format==='json' && JSON.parse(text)?.schema==='mtm-converter/1';
    if(text.length>(sheet?16_000_000:200_000)) return alertUser(sheet?'工作表超过 1600 万字符，请分组导入。':'工序原文超过 20 万字符，请按工站分组导入。');
    $('notice').hidden=true;
    const station=state.example?'':$('station').value;
    fill({station,text,format,explicit:ext==='json',inputPath:table?.inputPath,inputMode:$('input-mode').value});
    save();
    showSource(true);
    toast(table?'已导入 '+table.count+(format==='bank'?' 道题':' 行原文'):'已导入 '+file.name);
  } catch(error) {
    alertUser(error instanceof SyntaxError?'JSON 文件格式错误，请检查括号、引号和逗号。':error);
  } finally {
    button.lastChild.textContent='导入文件';
    pending(false);
  }
}

function exportMenu(value) {
  $('export-list').hidden=!value;
  $('export').setAttribute('aria-expanded',String(value));
}
async function exportFile(format) {
  exportMenu(false);
  if(state.busy||!state.rows.length)return;
  if(different()&&!confirm('原文或知识已变化。仍导出当前结果表？'))return;
  const start=performance.now();
  try{
    $('export').disabled=true;
    const blob=await dailyBlob(format);
    const name=(state.rows[0]?.station||state.segments[0]?.station||'动作明细').replace(/[\\/:*?"<>|]/g,'-');
    saveBlob(blob,'MTM-UAS_'+name+'.'+format);
    (state.performance??={}).exportMs=performance.now()-start;
    toast('已生成 '+format.toUpperCase()+' 文件');
  }catch(err){alertUser(err)}
  finally{$('export').disabled=false}
}

async function rerun(selectedId) {
  if(study?.autoBusy())return alertUser('请先暂停自动学习，再进行局部重析。');
  if(state.busy || different()) return alertUser('请先转换当前输入。');
  const row=state.rows[state.selected], mode=state.mode;
  if(typeof selectedId!=='string')selectedId='';
  if(!selectedId&&!row?.input.segmentIds.length)return alertUser('请选择有原文证据的结果行。');
  if(['ai','hybrid'].includes(mode) && !usableModel())return settings('model',mode);
  if(['ai','hybrid'].includes(mode)&&state.sourceMap?.path==='bank')return alertUser('题目表仅支持快速转换或本地 AI。');
  const ids=new Set(selectedId?[selectedId]:row.input.segmentIds);
  // Splits, joins and repeat pairs share source ranges and must move together.
  let prev;
  do {
    prev=ids.size;
    for(const r of state.rows) if(r.input.segmentIds.some(id=>ids.has(id)))r.input.segmentIds.forEach(id=>ids.add(id));
  } while(ids.size!==prev);
  const affected=r=>r.input.segmentIds.some(id=>ids.has(id));
  const source=state.segments.filter(s=>ids.has(s.id));
  if(!source.length)return alertUser('当前片段已变化，请重新转换。');
  const order=new Map(state.segments.map((s,i)=>[s.id,i]));
  let index=state.rows.findIndex(affected);
  if(index===-1){
    index=state.rows.findIndex(r=>r.input.segmentIds.some(id=>order.get(id)>order.get(source[0].id)));
    if(index===-1)index=state.rows.length;
  }
  if(!confirm((['ai','hybrid'].includes(mode)?'将向外部模型发送关联原文。':'')+'将按当前模式重新分析 '+source.length+' 个关联片段，替换这些片段的编辑与确认。独立重析不采用片段外的持物假设。'))return;
  controller=new AbortController();
  const progress=startProgress(controller,mode);
  pending(true);
  try {
    const start=performance.now();
    const priorFailed=state.analysis?.fallback?[]:state.analysis?.diagnostics?.failedIds||[];
    const one=await api('convert',{text:JSON.stringify(source.map(({id,...s})=>({...s,segmentId:id}))),inputPath:'scope',isolated:true,refresh:true,format:'json',mode,forceSemantic:mode!=='local',inputMode:$('input-mode').value,useExamples:mode!=='local' && $('use-examples').checked},{signal:controller.signal,progress:p=>{if(!['preview','embedded'].includes(p.stage))progress.show(p)}});
    if(one.diagnostics.cancelled || controller.signal.aborted) return progress.finish(one.diagnostics);
    await flushed();
    await daily(one);
    if(!one.rows.length)throw Error('没有可替换的片段，已保留原记录。');
    const retained=state.rows.filter(r=>!affected(r));
    retained.splice(index,0,...one.rows);
    const result=summarize({rows:retained,segments:state.segments,mode:'local',
      matches:{...state.matches,...one.matches},unmatchedSpans:{...state.unmatchedSpans,...one.unmatchedSpans},
      semanticActions:[...state.events.filter(e=>!ids.has(e.sourceSegmentId)),...(one.semanticActions||[])],
      excluded:[...state.excluded.filter(e=>!ids.has(e.segmentId)),...(one.excluded||[])],
      objects:{...state.objects,...one.objects},objectStates:{...state.objectStates,...one.objectStates},
      version:one.version,sourceMap:state.sourceMap,diagnostics:one.diagnostics,notice:one.notice});
    const unresolved=new Set();
    one.diagnostics.scopeIds=[...ids];
    one.diagnostics.status='局部重析 · 本机词库';
    recordAnalysis(one,false);state.edited=true;
    clearUndo();
    showResults(result,index);
    const elapsedMs=performance.now()-start;
    const d=one.diagnostics;
    state.performance={totalMs:elapsedMs,calls:d.callCount,partial:!!unresolved.size,failed:unresolved.size,
      stats:(d.batches||[]).map(b=>b.runtime).filter(Boolean),reason:unresolved.size?'局部重析后仍有未完成片段':''};
    setWorkbench({failed:unresolved.size,status:'局部重析',elapsedMs});
    remember(jobId,state.lastInput);
    progress.finish(one.diagnostics);
    $('retry').hidden=true;
  }catch(err){
    progress.finish(null,err.message);
    if(!controller.signal.aborted && err.name!=='AbortError' && $('results-page').hidden)alertUser(err);
  }
  finally{controller=null;pending(false)}
}
async function restoreHistory(entry){
  if(!canOverwrite()) return;
  if(different() && !confirm('打开历史会替换当前输入。是否继续？'))return;
  pending(true);
  try{
    if(historyTimer)await storeSheet();
    const result=await reopen(entry);
    clearUndo();
    await api('forget');
    closePanel();
    state.knowledgeChanged=false;
    state.lastInput=entry.input;state.edited=entry.edited;
    state.analysis={restored:true,local:[],ai:[],diagnostics:{mode:'recode',status:'历史复算',batches:[],callCount:0,success:true,reviewCount:0,input:result.inputStats}};
    state.resultMode='recode';jobId=entry.id;
    fill(entry.input);
    resetMetrics();
    showSource(false,false);
    showResults(result,entry.selected);
    $('table-wrap').scrollTo(0,0);
    toast('已按当前规则恢复工作表');
  }finally{pending(false);}
}

function resetMetrics(){
  state.performance=null;
  setWorkbench({status:'',elapsedMs:null,failed:state.analysis?.diagnostics?.failedIds?.length||0});
}
function wireWorkspace() {
  wireUndo(()=>{reflect();storeEdits()});
  async function showKnowledge(legacy=false,backup=false){
    if(study?.centerBusy())return;
    await flushed();
    $('correction-home').hidden=legacy;
    $('legacy-center').hidden=!legacy;
    $('journal-tab').setAttribute('aria-pressed',String(!legacy));
    $('archive-tab').setAttribute('aria-pressed',String(legacy));
    if(!legacy)return mountCorrections($('correction-home'),toast);
    study??=await import('./learning/center.js');
    await study.openCenter();
    if(backup)$('learning-center').querySelector('[data-lc="data"]')?.click();
  }
  $('journal-tab').onclick=()=>showKnowledge(false).catch(alertUser);
  $('archive-tab').onclick=()=>showKnowledge(true).catch(alertUser);
  $('correction-link').onclick=()=>switchPage('learning');
  $('history').onclick=()=>{
    if(study?.centerBusy())return toast('请先暂停或取消当前任务');
    if(!opening&&!state.busy)historyPanel(restoreHistory).catch(alertUser);
  };
  async function switchPage(page,backup=false) {
    if(opening || state.busy && !controller)return;
    if(controller && !['convert','results'].includes(page))return;
    if(study?.centerBusy())return toast('请先暂停或取消当前任务');
    if(page==='convert'){adapt();reflect()}
    const entering=page==='learning' && $('learning-center').hidden;
    opening=true;
    try {
      showPage(page);
      if(entering||backup)await showKnowledge(backup||!!study?.autoBusy(),backup);
    } catch(error){alertUser(error)} finally{opening=false}
  }
  for(const page of ['convert','results','learning','settings'])$('nav-'+page).onclick=()=>switchPage(page);
  document.addEventListener('mtm:auto-busy',()=>{
    const busy=!!study?.autoBusy();
    $('nav-learning').classList.toggle('running',busy);
    $('nav-learning').title=busy?'自动学习进行中，点击查看进度':'学习中心';
    $('nav-learning').setAttribute('aria-label',$('nav-learning').title);
  });
  $('backup-link').onclick=()=>switchPage('learning',true);
  $('examples-config').onclick=()=>settings('cases');
  $('device-config').onclick=()=>settings('embedded');
  $('endpoint').onclick=$('external-config').onclick=()=>settings('model');
  window.addEventListener('mtm-connection',({detail})=>{
    connection=detail.ok?'测试通过':'测试未通过';
    updateEndpoint();
  });
  $('external').onclick=()=>setMode(state.mode==='ai'?'ai':'hybrid');
  $('repeat').onclick=()=>{
    if(['ai','hybrid'].includes(state.mode) && usableModel() &&
      !confirm('将按'+(state.mode==='ai'?'全量':'按需')+'模式向外部模型 '+state.config.model.model+' 发送原文和相关判断条件，是否继续？'))return;
    convert(false,false,false,false,false,true);
  };
  $('copy-source').onclick=async()=>{
    const field=$('source');
    try{await navigator.clipboard.writeText(field.value);toast('原文已复制');}
    catch{field.focus();field.select();toast('浏览器未允许复制，已选中原文，请按 Ctrl+C');}
  };
  $('source').addEventListener('beforeinput',markReplacement);
  $('source').addEventListener('paste',markReplacement);
  $('paste').onclick=async()=>{
    const field=$('source');
    field.focus();
    try{
      const text=await navigator.clipboard.readText();
      if(!text)return toast('剪贴板中没有文字');
      if(state.busy || $('source-editor').hidden)return;
      markReplacement();
      field.setRangeText(text,field.selectionStart,field.selectionEnd,'end');
      field.dispatchEvent(new Event('input',{bubbles:true}));
      toast('已粘贴');
    }catch{toast('浏览器未允许读取剪贴板，请按 Ctrl+V 粘贴');}
  };
  // This preference only applies to the browser-local semantic path.
  try {$('learning-enabled').checked=localStorage.getItem('mtm:learning:enabled')!=='off'} catch {}
  $('learning-enabled').onchange=()=>{
    try {localStorage.setItem('mtm:learning:enabled',$('learning-enabled').checked?'on':'off')}
    catch {toast('学习开关仅在当前页面生效')}
    $('retry').hidden=true;
    dispatchEvent(new Event('knowledge-changed'));
  };
  $('try-local').onclick=()=>convert(false,false,false,true);
  $('fix-model').onclick=()=>settings('model');
  $('force-ai').onclick=()=>{
    if(!$('source').value.trim())return showSource(true);
    setMode('embedded',true);
    convert(false,false,false,false,true);
  };
  $('embedded').onclick=()=>setMode('embedded',true);
  document.addEventListener('click',e=>{
    for(const box of document.querySelectorAll('.dropdown[open]')){
      if(!box.contains(e.target)||e.target.closest('button')) box.open=false;
    }
  });
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape') for(const box of document.querySelectorAll('.dropdown[open]')){
      box.open=false;
      box.querySelector('summary').focus();
    }
  });
  $('retry').onclick=()=>convert(false,false,true);
  $('use-examples').onchange=()=>{$('retry').hidden=true;};
  $('rerun').onclick=rerun;
  $('empty-source').onclick=$('source-detail').onclick=()=>{
    if(state.busy)return;
    showBoundaries({stale:different(),rerun,apply:async cuts=>{
      const prior=checkpoint();
      setCuts(cuts);reflect();
      await convert(false,false,false,false,false,true,prior);
    }});
  };
  $('hub').onclick=()=>openHub().catch(alertUser);
  $('sos').onclick=()=>openCorpus().catch(alertUser);
  $('hybrid').onclick=()=>setMode('hybrid');
  addEventListener('knowledge-changed',()=>{ if(state.rows.length||state.segments.length){resetProgress();state.knowledgeChanged=true;$('outdated').hidden=false;$('outdated').textContent='本机知识已更新，重新转换后生效。';} });
  wireResults({openTrace:html=>openPanel('详细判定依据',html),edit:i=>editAction(i,recode),recode,error:alertUser});
  $('panel').oncancel=event=>{ if(state.busy) event.preventDefault(); };
  $('panel').onclick=event=>{ if(event.target.closest('[data-close],#close-dialog')&&!state.busy) closePanel(); };
  $('to-learning').onclick=()=>{$('notice').hidden=true;switchPage('learning')};
  $('notice-close').onclick=()=>{$('notice').hidden=true;};
  $('example').onclick=()=> {
    if(!state.example && $('source').value.trim() && !confirm('载入示例将替换当前输入并进行本地转换。是否继续？')) return;
    convert(true);
  };
  $('clear').onclick=()=>{
    if((state.edited || !state.example) && !confirm('清空当前原文和结果？已保存的历史记录会保留。')) return;
    if(historyTimer)storeSheet();
    clearUndo();
    const station=state.example?'':$('station').value;
    fill({station,format:'text',text:''});
    resetProgress();
    jobId=null;
    api('forget',{clearSheet:true}).catch(alertUser);
    state.lastInput=null;
    state.analysis=null;
    $('use-examples').checked=false;
    state.edited=false;
    state.resultMode='';
    resetMetrics();
    showResults({rows:[],segments:[]});
    showSource(true);
    toast('已清空当前工作区');
  };
  for(const id of ['source','station','format','input-mode']) $(id).oninput=()=>{
    if(!controller)resetProgress();
    state.example=false;
    if(id==='source'||id==='format')adapt(id);
    if(id!=='source')setMode(state.mode);
    reflect();
    clearTimeout(saveTimer);
    saveTimer=setTimeout(save,250);
  };
  window.addEventListener('pagehide',flushLocal);
  document.querySelectorAll('[data-action]').forEach(el=>{el.onclick=()=>{
    if(el.dataset.action==='settings') settings();
    if(el.dataset.action==='convert') convert();
    if(el.dataset.action==='import') $('file').click();
  };});
  $('file').onchange=event=>{importFile(event.target.files[0]);event.target.value='';};
  const drop=document.querySelector('.text-wrap');
  drop.ondragover=event=>{
    if(!event.dataTransfer.types.includes('Files'))return;
    event.preventDefault();drop.classList.add('drag');
  };
  drop.ondragleave=()=>drop.classList.remove('drag');
  drop.ondrop=event=>{
    if(!event.dataTransfer.files.length)return;
    event.preventDefault();drop.classList.remove('drag');
    importFile(event.dataTransfer.files[0]);
  };
  $('fallback').onclick=()=>convert(false,true);
  $('local').onclick=()=>setMode('local',true);
  $('ai').onclick=()=>setMode('ai');
  $('quick-defaults').onclick=()=>settings('defaults');
  $('rules-status').onclick=()=>settings('rules');
  $('insert').onclick=()=>editAction(state.selected,recode,true);
  $('split').onclick=()=>splitAction(recode);
  $('merge').onclick=()=>mergeActions(recode);
  $('delete').onclick=()=>deleteAction(recode);
  $('recode').onclick=()=>recode(inputs(),state.selected,false);
  $('export').onclick=()=>exportMenu($('export-list').hidden);
  document.querySelectorAll('[data-export]').forEach(el=>{el.onclick=()=>exportFile(el.dataset.export);});
  document.addEventListener('click',event=>{if(!event.target.closest('.menu-host')) exportMenu(false);});
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape') exportMenu(false);
    if((event.ctrlKey || event.metaKey) && event.key==='Enter' && !event.isComposing && !$('workspace').hidden && !$('panel').open && !state.busy){
      event.preventDefault();if($('source-editor').hidden)$('repeat').click();else convert();
    }
  });
}

async function init() {
  mountIcons();
  pending(true);
  try {
    showConfig(await api('bootstrap'));
  } catch(error) {
    const label=$('empty').querySelector('strong');
    label.textContent='无法载入工作区';
    const retry=document.createElement('button');
    retry.className='primary';
    retry.textContent='重新加载';
    retry.onclick=()=>location.reload();
    $('empty').append(retry);
    $('go-input').hidden=true;
    showSource(false,false);
    $('table-wrap').inert=false;
    $('table-wrap').setAttribute('aria-busy','false');
    $('workspace').setAttribute('aria-busy','false');
    $('notice-close').onclick=()=>{$('notice').hidden=true;};
    alertUser(error);
    return;
  }
  let restored;
  try {restored=JSON.parse(localStorage.getItem(workspaceKey));} catch { /* Storage unavailable. */ }
  pending(false);
  wireWorkspace();
  initWorkbench();
  if(restored?.input && Array.isArray(restored.inputs)){
    jobId=restored.jobId;
    fill(restored.input,restored.example);
    state.segments=restored.segments;
    state.lastInput=restored.lastInput && {inputMode:defaultMode,...restored.lastInput};
    state.edited=restored.edited;
    state.resultMode=restored.resultMode;
    state.analysis=restored.analysis || null;
    if(restored.inputs.length || (state.segments?.length && (!state.analysis || state.analysis.diagnostics.success || state.analysis.fallback))) {
      try{
        const result=await reopen(restored);
        state.analysis={restored:true,local:[],ai:[],diagnostics:result.diagnostics||{mode:'recode',success:true,callCount:0,batches:[]}};
        showResults(result,restored.selected);
      }catch(err){alertUser('未能恢复上次编辑，请从历史记录打开。'+err.message)}
      resetMetrics();
      showSource(!state.rows.length||different(),false);
    } else showResults({rows:[]});
  } else {
    showResults({rows:[],segments:[]});
  }
  const warning=preferenceNotice();
  if(warning) alertUser(new Error(warning));

}

init();
