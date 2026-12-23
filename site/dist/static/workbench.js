import { $, icon, state } from './common.js';

const view = {busy:false, hasRows:false, mode:'local', elapsedMs:null, failed:0, status:''};
const modeNames = {local:'词库匹配', embedded:'本地 AI', hybrid:'外部 AI · 按需', ai:'外部 AI · 全量', recode:'工作表重编'};
const duration = ms => ms < 1000 ? Math.round(ms)+' 毫秒' : (ms/1000).toFixed(2)+' 秒';
const compactScreen=globalThis.matchMedia?.('(max-width: 1000px)');
function fold(compact) {
  const shell=$('shell'), button=$('fold');
  shell.classList.toggle('compact',compact);
  button.setAttribute('aria-expanded',String(!compact));
  button.setAttribute('aria-label',compact?'展开导航':'收起导航');
}

// Visibility alone changes. The live editor, result grid and conversion worker
// have the same lifetime, even if a batch arrives while the table is hidden.
export function showPage(page,focus=true) {
  const input=page==='convert', results=page==='results';
  document.body.dataset.page=page;
  $('workspace').hidden=!input&&!results;
  $('source-editor').hidden=!input;
  $('results-page').hidden=!results;
  $('learning-center').hidden=page!=='learning';
  $('settings-center').hidden=page!=='settings';
  for(const item of document.querySelectorAll('#rail-links [aria-controls]')) {
    if(item.id==='nav-'+page)item.setAttribute('aria-current','page');
    else item.removeAttribute('aria-current');
  }
  for(const box of document.querySelectorAll('.dropdown[open]'))box.open=false;
  $('export-list').hidden=true;
  $('export').setAttribute('aria-expanded','false');
  const target=$({convert:'source',results:'result-heading',settings:'settings-heading',learning:'learning-center'}[page]);
  document.querySelector('.skip-work').href='#'+target.id;
  if(compactScreen?.matches)fold(true);
  if(focus)target.focus({preventScroll:true});
}
export function showSource(open,focus=true) {
  showPage(open?'convert':'results',focus);
}

export function setWorkbench(patch={}) {
  Object.assign(view,patch);
  const {busy,hasRows,mode,elapsedMs,failed,status}=view;
  const timed=!busy && Number.isFinite(elapsedMs);
  const external=mode==='ai'||mode==='hybrid';
  const configure=external&&!(state.config?.model?.configured&&state.config.model.enabled);
  const caption=busy?'转换进行中':configure?'配置外部 AI':external?'开始外部 AI 转换':mode==='embedded'?'开始本地 AI 转换':'开始转换';
  const run=$('run');
  if(run.textContent.trim()!==caption || !run.querySelector('svg'))run.innerHTML=icon(configure?'settings':'convert')+caption;
  run.title=caption+'（Ctrl + Enter）';
  $('workspace').dataset.running=String(!!busy);
  $('view-active').hidden=!busy;
  $('table-controls').disabled=!!busy || state.busy;
  $('analysis-details').disabled=state.busy;
  $('repeat').title='使用'+modeNames[mode]+'重新转换当前原文';
  $('repeat').disabled=state.busy || !$('source').value.trim();
  const clock=$('elapsed-time');
  clock.hidden=!timed;
  if(timed) {
    clock.dateTime='PT'+(elapsedMs/1000).toFixed(3)+'S';
    clock.textContent=duration(elapsedMs);
  }
  const unfinished=Array.isArray(failed)?failed.length:Number(failed)||0;
  $('unfinished').hidden=!unfinished;
  $('unfinished').textContent=unfinished?unfinished+' 段未完成':'';
  const note=typeof status==='string'?status.trim():'';
  const diagnostics=state.analysis?.diagnostics;
  const display=hasRows||state.excluded.length||diagnostics;
  const origin=modeNames[state.resultMode]||modeNames[diagnostics?.mode]||'工作表';
  const actual=diagnostics?.cached?'复用结果':diagnostics?.callCount?'调用模型 '+diagnostics.callCount+' 次':
    diagnostics?.callCount===0?'本机处理':'';
  $('run-method').textContent=busy?'正在转换':display?[origin,actual].filter(Boolean).join(' · '):'尚无转换记录';
  $('work-note').hidden=!note || note.length<=12;
  $('work-note').textContent=note;
  const progress=$('conversion-progress');
  const outcome=!progress.hidden && ({failed:'转换中断',cancelled:'已取消',partial:'部分完成'})[progress.dataset.state];
  $('work-status').textContent=busy?'转换中':outcome || (note && note.length<=12?note:display?'已有结果':'');
}

// The header and each row share a single menu. Anchor it to the invoking
// status button without inserting menus into the scrolling table.
function wireRowMenu() {
  const menu=$('row-menu'), box=$('row-actions');
  let anchor=null;
  function release() {
    anchor?.setAttribute('aria-expanded','false');
    anchor=null;
    menu.removeAttribute('data-anchored');
    menu.style.removeProperty('top');
    menu.style.removeProperty('right');
  }
  const close=()=>{ if(anchor) { box.open=false; release(); } };
  $('result-rows').addEventListener('click',event=>{
    const button=event.target.closest('[data-row-menu]');
    if(!button || state.busy || $('table-controls').disabled) return;
    event.stopPropagation();
    if(anchor===button && box.open) { close(); return; }
    for(const other of document.querySelectorAll('.dropdown[open]')) other.open=false;
    $('export-list').hidden=true;
    $('export').setAttribute('aria-expanded','false');
    release();
    anchor=button;
    button.setAttribute('aria-expanded','true');
    box.open=true;
    menu.dataset.anchored='true';
    const rect=button.getBoundingClientRect();
    const height=menu.offsetHeight;
    const y=rect.bottom+height+12<=innerHeight ? rect.bottom+4 : rect.top-height-4;
    menu.style.top=Math.max(8,Math.min(y,innerHeight-height-8))+'px';
    menu.style.right=Math.max(8,Math.min(innerWidth-rect.right,innerWidth-menu.offsetWidth-8))+'px';
    menu.querySelector('button:not(:disabled)')?.focus({preventScroll:true});
  });
  box.addEventListener('toggle',()=>{ if(!box.open) release(); });
  box.addEventListener('keydown',event=>{
    if(event.key==='Escape' && anchor) {
      event.stopPropagation();
      anchor.focus({preventScroll:true});
      close();
    }
  });
  box.addEventListener('focusout',event=>{
    if(event.relatedTarget && !box.contains(event.relatedTarget) && event.relatedTarget!==anchor) close();
  });
  $('table-wrap').addEventListener('scroll',close,{passive:true});
  window.addEventListener('resize',close);
}

export function initWorkbench() {
  $('edit-source-toggle').onclick=$('go-input').onclick=()=>showSource(true);
  $('view-active').onclick=()=>showSource(false);
  $('fold').onclick=()=>fold(!$('shell').classList.contains('compact'));
  fold(!!compactScreen?.matches);
  compactScreen?.addEventListener?.('change',e=>fold(e.matches));
  document.addEventListener('pointerdown',e=>{
    if(compactScreen?.matches && !e.target.closest('#rail'))fold(true);
  });
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape' && compactScreen?.matches)fold(true);
  });
  $('export-list').addEventListener('keydown',event=>{
    if(event.key==='Escape') $('export').focus();
  });
  wireRowMenu();
  showSource(!state.rows.length,false);
  setWorkbench({mode:state.mode,hasRows:!!state.rows.length});
}
