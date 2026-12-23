// One entry point for the original app. All mutation and inference live in the Worker.
import {automatic} from './batch-center.js';
import {learningPaste as bankPaste} from '../bank/hint.js';
import {mountSharing,sourceChanged} from './sharing.js';
import {$, api, state, escape as h, icon, toast, saveBlob} from '../common.js';
import {
  button, steps, configLabel, entryForm, predictions, resultList, audit, batchLabel,
  batchHistory, isEval, summary, knowledgePage, backups, duration, pageSize
} from './views.js';

const request = (name,body={},opts) => api('learning/'+name,body,opts);
const home = () => $('legacy-center');
const filters = () => ({query:'',kind:'',status:'',page:0,size:pageSize});
let overview, detail, draft, catalogue, active, busy=false, view='auto', origin='auto';
const pages={history:0,entries:0,preview:0,versions:0};
let filter=filters(), onlyIssues=false;
const fresh = (kind='questions') => ({
  kind,text:'',format:'auto',filename:'',reviewed:false,preview:null,editedIds:false,
  sourceType:'synthetic',purpose:'learn',mode:state.mode==='embedded'?'embedded':'local'
});
const selectedId = () => detail?.batch.batchId;
export const autoBusy=()=>!!active?.automatic;
export const centerBusy=()=>busy&&!autoBusy();
const auto=automatic({request,monitor,redraw:draw,focus,confirmAction,refresh});

// Draft navigation is tab-local. Never put a file, preview or review consent
// in browser history, a backup, or the worker's committed batch.
const prior=[];
function remember(label){
  prior.push({draft:{...draft,reviewed:false},page:pages.preview,label});
  let size=0;
  for(let i=prior.length-1;i>=0;i--){
    size+=prior[i].draft.text.length;
    if(i<prior.length-3 || (i<prior.length-1 && size>64_000_000)){
      prior.splice(0,i+1);
      break;
    }
  }
}
function goBack(){
  const previous=prior.pop();
  if(!previous)return;
  draft=previous.draft;
  pages.preview=previous.page;
  draw(draft.preview?'lc-preview':'lc-text');
  toast(draft.kind==='answers'?'已返回上一步，首次预测已保留':'已返回上一步');
}

async function refresh() {
  const data=await request('overview');
  const changed=overview && data.version!==overview.version;
  overview=data;
  if(changed)window.dispatchEvent(new Event('knowledge-changed'));
}
function select(data) {
  prior.length=0;
  detail=data;
  draft=!data ? fresh() : data.batch.phase==='tested' && !data.batch.imported ? fresh('answers') : null;
  view='work';
  pages.entries=pages.preview=0;
  onlyIssues=false;
}
function clearError() {
  $('lc-error').textContent='';
  home().querySelectorAll('[aria-invalid]').forEach(el=>el.removeAttribute('aria-invalid'));
}
function failed(err,invalid) {
  const el=$('lc-error');
  el.textContent=err.message||'操作未完成，请重试。';
  invalid?.setAttribute('aria-invalid','true');
  (invalid||el).focus({preventScroll:true});
  el.scrollIntoView({block:'nearest'});
}
async function guard(operation) {
  if(busy)return;
  busy=true;
  clearError();
  $('lc-screen').setAttribute('aria-busy','true');
  try {await operation();}
  catch(error) {
    if(!overview || !$('lc-title')){
      $('lc-screen').innerHTML=button('retry','重新载入学习中心','refresh','lc-line');
    }
    failed(error,error.invalid);
  }
  finally {
    $('lc-screen').setAttribute('aria-busy','false');
    busy=false;
  }
}
function confirmAction(title,description,accept,danger=false) {
  const dialog=$('lc-confirm');
  dialog.innerHTML=`<form method="dialog">
    <h3 id="lc-confirm-title">${h(title)}</h3>
    <p>${h(description)}</p>
    <div class="lc-tools"><button value="cancel" class="lc-line" autofocus>取消</button>
    <button class="primary ${danger?'lc-destructive':''}" value="ok">${h(accept)}</button></div>
  </form>`;
  dialog.returnValue='';
  dialog.showModal();
  return new Promise(resolve=>dialog.onclose=()=>resolve(dialog.returnValue==='ok'));
}
function discard() {
  return !draft?.text || confirmAction('放弃未提交的输入？','已保存的测试结果将保留。','放弃输入',true);
}
function focus(id,top=false) {
  const el=$(id);
  if(!el || home().hidden)return;
  el.focus({preventScroll:true});
  el.scrollIntoView({block:top?'start':'nearest'});
}

function work() {
  const batch=detail?.batch, submitted=!!batch, evaluation=isEval(batch||draft);
  let step=submitted?2:0;
  if(!draft)step=batch.phase==='done'?4:detail.entries.every(e=>e.firstPrediction)?3:1;
  return `<section class="lc-sheet lc-flow">
    ${steps(step,evaluation)}
    ${draft ? entryForm(draft,detail,pages.preview,prior.at(-1)?.label) : summary(detail)}
  </section>${submitted ? (draft ? predictions(detail,pages.entries) : resultList(detail,pages.entries,onlyIssues)) : ''}`;
}
function markup() {
  if(view==='auto')return auto.markup();
  if(view==='history')return `<section class="lc-sheet" id="lc-history" tabindex="-1">${batchHistory(overview.batches,pages.history)}</section>`;
  if(view==='knowledge')return knowledgePage(catalogue,filter,overview,pages.versions);
  if(view==='backup')return backups();
  return work();
}
function draw(target='lc-title') {
  const title={auto:'自动学习',work:detail?'批次 '+selectedId():'新建测试',history:'批次记录',knowledge:'案例与知识',backup:'备份与同步'}[view];
  const atHome=view==='work',about=atHome&&detail;
  $('lc-screen').innerHTML=`<div class="lc-head">
    <div><div class="lc-batch-title"><h2 id="lc-title" tabindex="-1">${h(title)}</h2>
    ${about?button('delete','删除本批次','delete','lc-delete',`data-batch="${h(selectedId())}"`):''}</div>
    ${about?`<p class="lc-muted">${h(batchLabel(detail.batch))}</p>`:''}</div>
    <div class="lc-tools">
      ${view==='auto' ? [
        button('autoHistory','任务记录','history','lc-line'),button('manual','手动学习','edit'),
        button('knowledge','案例与知识','book'),button('data','备份与同步','export')
      ].join('') : atHome ? [
        button('automatic','自动学习','academy','lc-line'),
        about && draft?.kind==='answers' && detail.batch.phase==='done' ? button('closeSupplement','返回结果') :
          about && !detail.batch.imported && detail.batch.phase!=='done' ? button('new','新建测试','plus') : '',
        button('history','批次记录与删除','table','lc-line'),button('knowledge','案例与知识','book'),button('data','备份与同步','export')
      ].join('') : button('home',origin==='auto'?'返回自动学习':'返回测试','','lc-line')}
    </div>
  </div>${markup()}`;
  if(view==='auto')auto.mounted();
  if(view==='backup')mountSharing($('lc-sync'),confirmAction);
  if($('lc-text') && !draft?.preview){
    $('lc-text').value=draft.text;
    reflectPaste();
  }
  if(target==='lc-title')home().scrollTop=0;
  if(target)focus(target);
}

async function initialize(manual=false) {
  await refresh();
  if(!manual){
    view=origin='auto';
    await auto.initialize();
    draw();
    return;
  }
  origin='work';
  if(!draft && !detail){
    const latest=overview.batches.find(b=>!b.imported && b.phase!=='done');
    select(latest ? await request('batch',{batchId:latest.batchId}) : null);
  } else if(detail && !overview.batches.some(b=>b.batchId===selectedId())) {
    if(!draft?.text)select(null);
    else throw Error('此批次已在其他页面移除，请先复制保留未提交的答案。');
  } else if(detail) {
    const latest=await request('batch',{batchId:selectedId()});
    if(!latest || latest.batch.rev!==detail.batch.rev)select(latest);
    else detail=latest;
  }
  view='work';
  draw();
}

function dataFor(d=draft) {
  const data={kind:d.kind,format:d.format,text:d.text,sourceType:d.sourceType};
  if(d.kind==='answers')data.batchId=selectedId();
  return data;
}
// Once IDs have changed, serialize the narrow, validated document only.
// Never forward preview warnings or append answer data to a question.
function editedText(d,pretty=false) {
  const {batchId,cases,ruleVersion}=d.preview;
  const extra=d.kind==='answers'?{ruleVersion,reviewedByUser:false}:{};
  return JSON.stringify({schema:'mtm-learning-'+d.kind+'/1',batchId,...extra,cases},null,pretty?2:0);
}
function missing(message,invalid) {
  throw Object.assign(new Error(message),{invalid});
}
async function preview(d,file) {
  if(!file && !d.text.trim())missing('请先粘贴内容或导入文件。',$('lc-text'));
  const data={...dataFor(d),...file};
  if(data.format==='auto'&&bankPaste(data.text))data.format='bank';
  const before=draft.text;
  let result;
  try { result=await request('preview',data); }
  catch(e){if(d===draft)e.invalid=$('lc-text');throw e;}
  if(d.text!==data.text || d.sourceType!==data.sourceType || draft.text!==before)return;
  remember(d===draft?'上一步 · 返回输入':'上一步 · 撤销导入');
  if(result.bankText){
    d.text=result.bankText;
    d.format='bank';
    delete result.bankText;
  }
  d.preview=result;
  d.editedIds=false;
  d.reviewed=false;
  draft=d;
  pages.preview=0;
  draw('lc-preview');
}
async function readInput(file,legacy=false) {
  if(!file || !draft)return;
  draft.reviewed=false;
  if($('lc-reviewed'))$('lc-reviewed').checked=false;
  const before=draft.text;
  const format=file.name.split('.').pop().toLowerCase();
  if(!['txt','json','csv','tsv','xlsx'].includes(format))throw Error('请导入 TXT、JSON、CSV、TSV 或 XLSX 文件。');
  const next={...draft,filename:file.name,format,preview:null,reviewed:false,editedIds:false};
  if(!legacy && ['xlsx','csv'].includes(format)){
    if(file.size>(format==='xlsx'?12000000:64000000))throw Error('文件过大，请分批导入。');
    const buffer=await file.arrayBuffer();
    if(draft.text===before)await preview({...next,format:'bank',text:''},{ext:format,buffer});
    return;
  }
  if(format==='xlsx'){
    if(file.size>12000000)throw Error('Excel 文件过大，请分批导入。');
    next.text=await new Promise((resolve,reject)=>{
      const reader=new FileReader();
      reader.onerror=()=>reject(Error('无法读取 Excel 文件，请重新选择。'));
      reader.onabort=()=>reject(Error('已停止读取文件。'));
      reader.onload=()=>resolve(reader.result);
      reader.readAsDataURL(file);
    });
  } else {
    if(file.size>64000000)throw Error('文件过大，请分批导入。');
    try{next.text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());}
    catch{throw Error('请另存为 UTF-8 编码的文本或 XLSX 文件再导入。');}
  }
  // Commit the replacement to the form only after the worker accepts it.
  if(draft.text===before)await preview(next);
}
async function bankFile(opts,isExport=false){
  const file=isExport?
    await request('bankExport',{...dataFor(),fileType:opts.format}):
    await api('bank/template',{kind:opts.kind,format:opts.format});
  saveBlob(new Blob([file.bytes],{type:file.type}),file.name);
}
async function copySheet(kind,withIds=false){
  const header=await api('bank/header',{kind});
  const lines=[header.text];
  if(withIds){
    for(const e of detail.entries.filter(e=>!e.answer)){
      if(/^[=+@-]/.test(e.caseId))throw Error('题号可能被识别为公式，请使用 Excel 空白模板。');
      const id=e.caseId.includes('"')?'"'+e.caseId.replaceAll('"','""')+'"':e.caseId;
      lines.push(id+'\tU01'+'\t'.repeat(10));
    }
  }
  return copyText(lines.join('\r\n'),withIds?'本批答案模板':'表头',withIds?5:2);
}
async function template(downloadFormat) {
  const format=downloadFormat||'json';
  const data=await request('template',{kind:draft.kind,format,batchId:selectedId()});
  const text=data.text;
  const filename=(draft.kind==='answers'?'参考答案':'测试题')+'模板.'+format;
  if(downloadFormat){
    const mime={json:'application/json',txt:'text/plain',csv:'text/csv'}[format];
    saveBlob(new Blob([format==='csv'?'\uFEFF':'',text],{type:mime+';charset=utf-8'}),filename);
  } else await copyText(text,filename,5);
}
async function copyText(text,label,rows){
  try { await navigator.clipboard.writeText(text); toast('已复制'+label); }
  catch {
    const box=$('lc-clipboard');
    box.hidden=false;
    box.innerHTML=`<label>请选中并手动复制<textarea readonly rows="${rows}"></textarea></label>${button('hideClipboard','收起')}`;
    const el=box.querySelector('textarea');
    el.value=text;
    el.focus();
    el.select();
  }
}
function editText() {
  draft.reviewed=false;
  if(draft.editedIds || draft.format==='xlsx'){
    draft.text=editedText(draft,true);
    draft.format='json';
    draft.filename='';
  }
  draft.preview=null;
  draw('lc-text');
}
function awaitingPreview(){
  return !draft.preview && (draft.format==='bank'||(draft.format==='auto'&&bankPaste(draft.text)));
}
function reflectPaste(){
  const label=$('lc-submit-label'),check=awaitingPreview();
  label.textContent=check?'预览并检查':label.dataset.actionName;
  if($('lc-reviewed'))$('lc-reviewed').parentElement.hidden=check;
  home().querySelector('[data-lc="preview"]').hidden=check;
}
async function submit() {
  const answer=draft.kind==='answers';
  if(!draft.text.trim())missing('请粘贴'+(answer?'参考答案':'测试题')+'或导入文件。',$('lc-text'));
  if(awaitingPreview()){
    await preview(draft);
    return;
  }
  if(answer && !draft.reviewed)missing('请核对参考答案并勾选人工审核确认。',$('lc-reviewed'));
  const {text,format,sourceType}=dataFor();
  let payload={text,format};
  if(format==='bank')payload.bankBatch=draft.preview.batchId;
  else if(draft.preview && (draft.editedIds || format==='xlsx'))payload={text:editedText(draft),format:'json'};
  if(answer){
    const replace=!!draft.replace;
    if(replace&&!await confirmAction('替换已修改题目的答案？','按题号替换该题全部单元并撤回旧证据，首次预测保留。','确认修改'))return;
    const before=detail.entries;
    await run('grade',{...payload,batchId:selectedId(),reviewed:true,replace});
    if(replace){
      const changed=before.filter(e=>e.answer&&JSON.stringify(e.answer)!==
        JSON.stringify(detail.entries.find(t=>t.caseId===e.caseId)?.answer));
      if(changed.length)sourceChanged({batchId:selectedId(),caseIds:changed.map(e=>e.caseId)}).catch(()=>toast('请在个人同步中核对旧答案。'));
    }
  }
  else await run('start',{...payload,sourceType,purpose:draft.purpose,mode:draft.mode,enhanced:$('learning-enabled')?.checked!==false});
}

function updateProgress(p) {
  if(!active)return;
  const status=$('lc-model');
  // Model byte counts describe the current model load, never a fraction of
  // the batch. Keep committed cases and the main progress bar independent.
  if(p.event){
    const {stage,bytes,total,gpu}=p.event;
    const label={
      download:'下载本机模型',verify:'校验模型缓存',initialize:gpu?'载入模型至 GPU':'载入模型至 CPU',
      cpu:'显卡不可用，正在切换至 CPU',analyzing:'本机 AI 正在分析',ready:'本机 AI 已就绪'
    }[stage];
    if(label){
      const hasBytes=(stage==='download'||stage==='verify') && Number.isFinite(bytes) && total>0;
      status.textContent=label+(hasBytes?` · ${(bytes/1e9).toFixed(2)} / ${(total/1e9).toFixed(2)} GB`:'');
    }
  }
  if(!p.learning)return;
  if(!p.event)status.textContent='';
  if(active.automatic){
    if(Number.isFinite(p.elapsedMs))active.base=p.elapsedMs-(performance.now()-active.start);
    $('lc-eta').textContent=Number.isFinite(p.etaMs)?'本阶段预计剩余 '+duration(p.etaMs):'剩余时间估算中';
  }
  const {stage,done,total,success,failed,pending,batchId}=p;
  if(batchId)active.batchId=batchId;
  if(stage && $('lc-stage').textContent!==stage)$('lc-stage').textContent=stage;
  if(total>0 && Number.isFinite(done)){
    const track=$('lc-track');
    track.max=total;
    track.value=done;
    track.hidden=false;
    const unit=/^(独立对照|独立评估|附加对照|任务已保存|核对审核范围)/.test(stage)?'次':'题';
    track.setAttribute('aria-valuetext',`已完成 ${done} / ${total} ${unit}`);
    $('lc-amount').textContent=`${done} / ${total} ${unit}`;
  }
  $('lc-counts').textContent=[['成功',success],['失败',failed],[active.automatic?'待处理':'待核实',pending]]
    .filter(([,v])=>Number.isFinite(v)).map(([name,n])=>name+' '+n).join(' · ');
}
async function monitor(operation,previous) {
  const task=active={automatic:true,controller:new AbortController(),batchId:previous?.taskId,
    start:performance.now(),base:previous?.elapsedMs||0};
  document.dispatchEvent(new Event('mtm:auto-busy'));
  const panel=$('lc-task');
  $('lc-screen').hidden=true;
  panel.hidden=false;
  panel.innerHTML=`<div class="lc-heading"><h2 role="status" id="lc-stage" tabindex="-1">准备本机任务</h2>
    <time id="lc-clock"></time></div>
    <progress id="lc-track" aria-labelledby="lc-stage"></progress>
    <div class="lc-lineup"><strong id="lc-amount"></strong><span class="lc-muted" id="lc-counts"></span>
    <span id="lc-eta" class="lc-muted">剩余时间估算中</span></div>
    <p id="lc-model" class="lc-muted"></p>
    <p class="lc-muted">可以切换到其他页面。关闭浏览器、休眠或后台挂起时任务可能中断，重新打开后可从已保存进度继续。</p>
    <div class="lc-lineup"><span role="status" class="lc-muted lc-grow" id="lc-wait"></span>
    ${button('pause','暂停','','lc-line')+button('cancel','取消本次处理','','lc-line')}</div>`;
  focus('lc-stage');
  const clock=()=>$('lc-clock').textContent='已用 '+duration(task.base+performance.now()-task.start);
  clock();
  const timer=setInterval(clock,500);
  const stage=name=>{$('lc-stage').textContent=name};
  try{
    await operation({
      id:()=>task.batchId,stage,stopped:()=>task.pause||task.controller.signal.aborted,
      run:(op,body)=>request(op,body,{signal:task.controller.signal,progress:updateProgress})
    });
  }finally{
    clearInterval(timer);
    active=null;
    panel.hidden=true;
    panel.replaceChildren();
    $('lc-screen').hidden=false;
    document.dispatchEvent(new Event('mtm:auto-busy'));
    draw();
  }
}
async function run(op,body) {
  const task=active={batchId:body.batchId,controller:new AbortController(),start:performance.now()};
  const stage={regrade:'复用首次预测，重新判题',removeAnswer:'撤回本题审核证据',retry:'仅重试异常题',recheck:'本机复核备份',start:'导入测试题',grade:'核对参考答案',resume:'恢复上次进度',compare:'准备独立评估',reflect:'准备本机 AI 归因'}[op];
  const panel=$('lc-task');
  $('lc-screen').hidden=true;
  panel.hidden=false;
  panel.innerHTML=`<div class="lc-heading">
      <h2 role="status" id="lc-stage" tabindex="-1">${stage}</h2>
      <time id="lc-clock"></time>
    </div>
    <progress id="lc-track" aria-labelledby="lc-stage" hidden></progress>
    <div class="lc-lineup"><strong id="lc-amount"></strong><span class="lc-muted" id="lc-counts"></span></div>
    <p id="lc-model" class="lc-muted"></p>
    <div class="lc-lineup"><span role="status" class="lc-muted lc-grow" id="lc-wait"></span>
      ${button('pause','暂停','','lc-line')+button('cancel','取消本次处理','','lc-line')}
    </div>`;
  focus('lc-stage');
  const clock=()=>$('lc-clock').textContent=duration(performance.now()-task.start);
  clock();
  const timer=setInterval(clock,500);
  try {
    const data=await request(op,body,{signal:task.controller.signal,progress:updateProgress});
    if(op==='start' && overview.batches.some(b=>b.batchId===data.batch.batchId && b.rev===data.batch.rev)){
      toast('已打开相同批次的原记录');
    }
    // A pause/cancel can arrive before the answers have even been committed.
    if(op!=='grade'||data.batch.rev!==detail.batch.rev)select(data);
    await refresh();
  } catch(error) {
    // If a write failed after a task started, prefer its last committed checkpoint.
    try {
      await refresh();
      if(task.batchId && overview.batches.some(b=>b.batchId===task.batchId)){
        const data=await request('batch',{batchId:task.batchId});
        if(data && (!detail || data.batch.rev!==detail.batch.rev))select(data);
      }
    } catch { /* keep the task's own storage/validation error */ }
    throw error;
  } finally {
    clearInterval(timer);
    active=null;
    panel.hidden=true;
    panel.replaceChildren();
    $('lc-screen').hidden=false;
    draw();
  }
}
async function interrupt(action,button) {
  const task=active;
  if(!task || button.disabled)return;
  button.disabled=true;
  const wait=$('lc-wait');
  if(action==='cancel'){
    $('lc-task').querySelector('[data-lc="pause"]').disabled=true;
    wait.textContent='正在取消，已完成的结果将保留。';
    task.controller.abort();
  } else {
    task.pause=true;
    wait.textContent='处理完当前题后暂停。';
    try {await request('pause',{batchId:task.batchId});}
    catch(error){
      if(active===task){task.pause=false;button.disabled=false;failed(error);}
    }
  }
}

async function search(params=filter,target='lc-title') {
  const result=await request('catalogue',params);
  if(params.page && params.page*pageSize>=result.total)return search({...params,page:0},target);
  catalogue=result;
  filter=params;
  pages.versions=0;
  view='knowledge';
  draw(target);
}
async function loadPage({page,for:id}) {
  const n=Number(page);
  if(id==='knowledge')return search({...filter,page:n},'lc-matches');
  pages[id]=n;
  if(id==='versions'){
    draw(null);
    $('lc-versions').open=true;
    focus('lc-versions',true);
    return;
  }
  draw(id==='entries' ? (draft?'lc-first':'lc-rows') : 'lc-'+id);
}
async function lookup(index) {
  if(!await discard())return;
  const {batchId}=overview.batches[index];
  const data=await request('batch',{batchId});
  if(!data)throw Error('批次已移除，请重新载入批次记录。');
  select(data);
  draw();
}
async function mutate(action,opts) {
  if(action==='delete'){
    const batchId=opts.batch;
    const batch=overview.batches.find(b=>b.batchId===batchId);
    if(!batch)throw Error('找不到此批次，请重新打开批次记录。');
    const pending=batchId===selectedId()&&draft?.text?'未提交的答案也会丢弃。':'';
    if(!await confirmAction('删除批次 '+batchId+'？',`将从列表移除这批 ${batch.count} 题，停用相关知识并保留历史记录。${pending}已开启个人同步时，也会撤回本批已共享的题目。`,'确认删除',true))return;
    await request('delete',{batchId});
    sourceChanged({batchId,deleted:true}).catch(()=>toast('本机已移除，请在个人同步中核对记录。'));
    if(batchId===selectedId()){select(null);view='history';}
    await refresh();
    pages.history=Math.min(pages.history,Math.max(0,Math.ceil(overview.batches.length/pageSize)-1));
    draw();
    toast('批次已删除');
    return;
  }
  if(action==='disable'){
    const item=catalogue.items[opts.index];
    if(!await confirmAction('停用此知识？',(item.trigger||item.hint||item.id)+'。已授权的对应共享题也将停用。','停用'))return;
    await request('disable',{id:item.id});
    sourceChanged({knowledgeId:item.id}).catch(()=>toast('本机已停用，请在个人同步中核对记录。'));
  } else {
    const version=Number(opts.version);
    if(!await confirmAction('回滚到知识版本 '+version+'？','新转换将按该版本检索。已删除或隔离的来源不会重新启用。','回滚',true))return;
    await request('rollback',{version});
  }
  await refresh();
  await search(filter);
  toast(action==='disable'?'知识已停用':'知识版本已回滚');
}
async function exportData() {
  const kind=$('lc-export-kind').value;
  const jsonl=kind==='jsonl';
  const {text}=await request('backup',{kind});
  if(!text)throw Error('当前没有可导出的审核案例。');
  const name=`MTM-Learning-${kind}-${new Date().toISOString().slice(0,10)}.${jsonl?'jsonl':'json'}`;
  saveBlob(new Blob([text],{type:jsonl?'application/x-ndjson':'application/json'}),name);
}
async function restore(file) {
  if(!file || !await confirmAction('从备份恢复？',file.name+' 中的资料将导入本机，已有记录保留。','恢复备份'))return;
  const result=await request('restore',{text:await file.text()});
  await refresh();
  $('lc-restored').textContent=`恢复完成，新增 ${result.added}，跳过 ${result.skipped}，隔离 ${result.quarantined}。`;
}
async function handle(action,opts) {
  if(action==='manual')return initialize(true);
  if(action==='automatic')return initialize();
  if(action.startsWith('auto'))return auto.handle(action,opts);
  if(['work','auto'].includes(view))origin=view;
  switch(action){
    case 'retry':return initialize();
    case 'home':view=origin;break;
    case 'history':await refresh();view='history';pages.history=0;break;
    case 'knowledge':await refresh();return search(filters());
    case 'data':view='backup';break;
    case 'new':if(await discard())select(null);else return;break;
    case 'regrade':
      if(await confirmAction('重新判题？','复用冻结的首次作答，只重判历史记录、未解决或隔离的题目。','重新判题'))
        return run('regrade',{batchId:selectedId()});
      return;
    case 'removeAnswer':{
      const {caseId}=detail.entries[opts.index];
      if(await confirmAction('撤销 '+caseId+' 的答案？','本题贡献的学习证据将撤回，原始题目与首答保留。','撤销答案',true)){
        await run('removeAnswer',{batchId:selectedId(),caseId});
        sourceChanged({batchId:selectedId(),caseIds:[caseId]}).catch(()=>toast('请在个人同步中核对旧答案。'));
      }
      return;
    }
    case 'revise':{
      const e=detail.entries[opts.index];
      prior.length=0;
      draft={...fresh('answers'),replace:true};
      const rows=e.answer.expectedUnits;
      if(rows.every(u=>u.sourceEvidence&&u.standardDescription&&u.status&&u.codes.length<2&&
          !u.events?.length&&!u.acceptableAlternatives?.length&&!u.actionFamily)){
        const field=v=>v==null?'':typeof v==='object'?JSON.stringify(v):String(v);
        const cell=v=>/[\t\r\n"]/.test(v)?'"'+v.replaceAll('"','""')+'"':v;
        draft.format='bank';
        draft.text=rows.map(u=>[e.caseId,u.unitId,u.invalidCode||u.codes[0],u.quantity,u.status,
          u.segmentIds?.join('|'),u.sourceEvidence,u.standardDescription,u.frequency,u.parameters,
          u.parameterSources,u.reviewNote].map(field).map(cell).join('\t')).join('\n');
      }else{
        const {reviewedByUser,ruleVersion,...answer}=e.answer;
        draft.format='json';
        draft.text=JSON.stringify({schema:'mtm-learning-answers/1',batchId:selectedId(),ruleVersion,reviewedByUser:false,cases:[answer]},null,2);
      }
      pages.preview=0;
      break;
    }
    case 'supplement':prior.length=0;draft=fresh('answers');pages.entries=pages.preview=0;break;
    case 'closeSupplement':if(!await discard())return;prior.length=0;draft=null;break;
    case 'batch':return lookup(opts.index);
    case 'file':return $('lc-file').click();
    case 'back':return goBack();
    case 'templates':{
      const box=$('lc-templates');
      box.hidden=!box.hidden;
      home().querySelector('[data-lc="templates"]').setAttribute('aria-expanded',String(!box.hidden));
      return;
    }
    case 'legacy':return $('lc-legacy').click();
    case 'blank':return bankFile(opts);
    case 'bankExport':return bankFile(opts,true);
    case 'copyBatch':return copySheet('answers',true);
    case 'preview':return preview(draft);
    case 'edit':return editText();
    case 'copy':return template();
    case 'header':return copySheet(opts.kind);
    case 'hideClipboard':$('lc-clipboard').hidden=true;home().querySelector('[data-lc="templates"],.lc-auto-templates summary')?.focus();return;
    case 'download':return template(opts.format);
    case 'retryFailed':
      if(await discard())return run('retry',{batchId:selectedId()});
      return;
    case 'recheck':
      if(await confirmAction('已人工复核这批答案？','本机将重新解析题目、审核答案。仅采用通过核验的经验，原备份保留。','已核对，重新核验')){
        return run('recheck',{batchId:selectedId(),reviewed:true});
      }
      return;
    case 'resume':
    case 'reflect':
    case 'compare':return run(action,{batchId:selectedId()});
    case 'page':return loadPage(opts);
    case 'reset':return search(filters());
    case 'restore':return $('lc-restore-file').click();
    case 'backup':return exportData();
    case 'rollback':
    case 'disable':
    case 'delete':return mutate(action,opts);
    default:return;
  }
  draw();
}

function edit(event) {
  const el=event.target;
  clearError();
  if(el.closest('#lc-auto-entry') && el.type!=='file')return auto.edit(el);
  if(!draft || !el.closest('#lc-entry'))return;
  if(el.id==='lc-reviewed'){draft.reviewed=el.checked;return;}
  if(el.id==='lc-text'){
    if(event.inputType==='insertFromPaste' || event.inputType==='insertFromDrop'){
      remember('上一步 · 撤销粘贴');
      const back=home().querySelector('[data-lc="back"]');
      back.hidden=false;
      back.textContent=prior.at(-1).label;
    }
    draft.text=el.value;
    if(!el.value || draft.format!=='bank')draft.format='auto';
    reflectPaste();
    draft.filename='';
  } else if(el.id==='lc-batch-id' || el.dataset.case!==undefined){
    draft.editedIds=true;
    if(el.id==='lc-batch-id')draft.preview.batchId=el.value.trim();
    else draft.preview.cases[Number(el.dataset.case)].caseId=el.value.trim();
  } else return;
  draft.reviewed=false;
  if($('lc-reviewed'))$('lc-reviewed').checked=false;
}
function change(event) {
  const el=event.target;
  if(el.type==='file'){
    const file=el.files?.[0];
    el.value='';
    if(el.id.startsWith('lc-auto-')){
      clearError();
      return auto.addFile(el.id.slice(8),file).catch(failed);
    }
    guard(()=>['lc-file','lc-legacy'].includes(el.id)?readInput(file,el.id==='lc-legacy'):restore(file));
  } else if(el.id.startsWith('lc-auto-'))auto.change(el);
  else if(el.id==='lc-issues'){
    onlyIssues=el.checked;
    pages.entries=0;
    draw('lc-issues');
  } else if(el.closest('#lc-config')){
    draft.sourceType=$('lc-source').value;
    draft.purpose=$('lc-purpose').value;
    draft.mode=$('lc-mode').value;
    $('lc-config-label').textContent=configLabel(draft);
    $('lc-screen').querySelector('.lc-steps').outerHTML=steps(0,isEval(draft));
  }
}

function mount(root) {
  root.innerHTML=`<div class="lc-wrap">
    <div role="alert" id="lc-error" tabindex="-1"></div>
    <section id="lc-task" class="lc-sheet" hidden></section>
    <div id="lc-screen"><p class="lc-muted" role="status">正在读取本机批次…</p></div>
    <dialog id="lc-confirm" aria-labelledby="lc-confirm-title"></dialog>
  </div>`;
  root.addEventListener('input',edit);
  root.addEventListener('change',change);
  root.addEventListener('dragover',event=>{
    if(!event.dataTransfer.types.includes('Files'))return;
    event.preventDefault();
    if(!busy && !$('lc-screen').hidden)($('lc-entry')||$('lc-auto-entry'))?.classList.add('lc-drop');
  });
  root.addEventListener('dragleave',event=>{
    if(!root.contains(event.relatedTarget))($('lc-entry')||$('lc-auto-entry'))?.classList.remove('lc-drop');
  });
  root.addEventListener('drop',event=>{
    const files=event.dataTransfer.files;
    if(!files.length)return;
    event.preventDefault();
    ($('lc-entry')||$('lc-auto-entry'))?.classList.remove('lc-drop');
    if(busy||!$('lc-entry')&&!$('lc-auto-entry'))return;
    if(files.length>1)return failed(Error('请一次导入一个文件。'));
    if($('lc-auto-entry')){
      const q=$('lc-auto-q'),a=$('lc-auto-a');
      if(q&&a&&!event.target.closest('.lc-auto-files>div'))return failed(Error('请将文件拖到对应的文件选择栏。'));
      const field=event.target.closest('.lc-auto-files>div')?.querySelector('input');
      return guard(()=>auto.addFile((field||q||a).id.slice(8),files[0]));
    }
    guard(()=>readInput(files[0]));
  });
  root.addEventListener('click',event=>{
    const b=event.target.closest('button[data-lc]');
    if(!b)return;
    const action=b.dataset.lc;
    if(action==='pause'||action==='cancel')interrupt(action,b);
    else guard(()=>handle(action,b.dataset));
  });
  root.addEventListener('toggle',event=>{
    const el=event.target;
    if(view==='auto')auto.toggle(el);
    if(el.open && el.dataset.entry!==undefined && el.childElementCount===1){
      el.insertAdjacentHTML('beforeend',audit(detail.entries[Number(el.dataset.entry)]));
    }
  },true);
  root.addEventListener('submit',event=>{
    const id=event.target.id;
    if(id==='lc-auto-entry'){event.preventDefault();return guard(auto.submit)}
    if(id!=='lc-entry' && id!=='lc-search')return;
    event.preventDefault();
    if(id==='lc-entry')guard(submit);
    else guard(()=>search({...filter,page:0,query:$('lc-query').value.trim(),kind:$('lc-kind').value,status:$('lc-status').value},'lc-matches'));
  });
  root.addEventListener('keydown',event=>{
    if(event.key==='Enter' && (event.ctrlKey||event.metaKey) && !event.isComposing && event.target.closest('#lc-entry,#lc-auto-entry')){
      event.preventDefault();
      event.target.closest('form').requestSubmit();
    }
  });
}

export async function openCenter() {
  if(!$('lc-screen'))mount(home());
  await guard(initialize);
}
