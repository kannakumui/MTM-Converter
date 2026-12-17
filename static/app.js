import { $, state, api, icon, mountIcons, alertUser, openPanel, closePanel, saveBlob, toast } from './common.js';
import { inputs, renderRows, wireResults } from './results.js';
import { editAction, mergeActions, splitAction, deleteAction } from './editor.js';
import { openSettings } from './settings.js';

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
let controller, saveTimer;
const input=()=>({station:$('station').value,text:$('source').value,format:$('format').value});
const different=()=>!!state.lastInput && Object.entries(input()).some(([k,v])=>v!==state.lastInput[k]);
const usableModel=()=>state.config?.model?.configured && state.config.model.enabled;

function save() {
  clearTimeout(saveTimer);
  if (!state.config) return;
  try {
    localStorage.setItem(workspaceKey,JSON.stringify({
      input:input(),segments:state.segments,inputs:state.rows.map(r=>r.input),selected:state.selected,
      edited:state.edited,example:state.example,lastInput:state.lastInput,resultMode:state.resultMode
    }));
    $('save-status').textContent='已保存到本机';
  } catch {
    $('save-status').textContent='未能本地保存，请导出结果';
  }
}
function reflect() {
  const value=$('source').value;
  $('demo-label').hidden=!state.example;
  $('source').classList.toggle('json',$('format').value==='json');
  $('source-count').textContent=value.length.toLocaleString('zh-CN')+' 字符';
  $('clear').disabled=!value && !state.rows.length;
  $('outdated').hidden=!different() || (!state.rows.length && !state.excluded.length);
  $('outdated').textContent='输入已更改，当前表格仍为上次结果。请重新转换以更新。';
  if(!controller) $('run').disabled=$('nav-convert').disabled=!value.trim();
}

function fill(data, isExample=false) {
  state.example=isExample;
  $('source').value=data.text;
  $('source').setSelectionRange(0,0);
  $('source').scrollTop=0;
  $('station').value=data.station;
  $('format').value=data.format;
  reflect();
}

function setMode(mode='local') {
  state.mode=mode;
  for(const id of ['local','ai']) $(id).setAttribute('aria-pressed',String(mode===id));
  const model=state.config.model;
  const status=!model.configured?'AI 模型未配置':!model.enabled?'AI 模型未启用':
    (mode==='ai'?'将发送至 ':'AI 已就绪 · ')+model.model;
  $('model-status').innerHTML=icon('dot')+'<span></span>'+icon('right');
  $('model-status').querySelector('span').textContent=status;
  $('model-status').classList.toggle('online',!!usableModel());
  $('model-status').title=mode==='ai'?'点击开始转换后，原文将发送至 '+model.baseUrl:'查看或修改模型设置';
}

function showConfig(config) {
  state.config=config;
  setMode(usableModel()?state.mode:'local');
  $('rules-status').innerHTML=icon('book')+'<span></span>';
  $('rules-status').lastElementChild.textContent='MTM-UAS 规则库 v'+config.rules.版本;
  $('engine').textContent=config.engine;
}

function pending(value) {
  state.busy=value;
  $('workspace').setAttribute('aria-busy',String(value));
  document.querySelectorAll('.mast nav,.source .pane-top,.source-line,.input-block,.mode-block,.results,.status-line,#dialog-content').forEach(el=>{el.inert=value;});
  $('close-dialog').disabled=value;
  $('run').disabled=value && !controller;
  $('run').innerHTML=controller?icon('close')+'转换中 · 取消':icon('convert')+'开始转换';
  if(!value) reflect();
}

function showResults(result, index=0) {
  if(result.segments) state.segments=result.segments;
  if(result.mode) state.resultMode=result.mode;
  state.rows=result.rows;
  state.excluded=result.excluded||[];
  state.version=result.version;
  state.selected=index;
  state.warnings=result.warnings||[];
  renderRows();
  reflect();
  const modeLabel={ai:'AI 解析',local:'本地解析'}[state.resultMode];
  $('engine').textContent=[state.config.engine,state.rows.length && modeLabel?'结果来自'+modeLabel:''].filter(Boolean).join(' · ');
  $('notice').hidden=true;
  if(state.warnings.length) alertUser(state.warnings.join('　'));
  save();
}

async function recode(list, index, edited=true) {
  if(state.busy) return;
  pending(true);
  try {
    const result=await api('recode',{inputs:list,segments:state.segments});
    if ($('panel').open) closePanel();
    if(edited) state.edited=true;
    showResults(result,index);
    const target=$('result-rows').children[state.selected];
    const wrap=$('table-wrap');
    if(target){
      const a=target.getBoundingClientRect(), b=wrap.getBoundingClientRect();
      if(a.bottom>b.bottom) wrap.scrollTop+=a.bottom-b.bottom;
      if(a.top<b.top+42) wrap.scrollTop-=b.top+42-a.top;
    }
    if(state.rows.some(r=>r.audit.invalidated)) toast('动作或条件有变，原确认已失效，请重新核实');
    else if(!edited) toast('已按当前规则重新审核');
  } catch (error) {
    renderRows();
    alertUser(error);
  } finally { pending(false); }
}

function canOverwrite(){
  return !state.edited || !state.rows.length || confirm('重新转换会覆盖已编辑的结果。是否继续？');
}

async function convert(isExample=false) {
  if(controller){controller.abort();return;}
  if(state.busy || !state.config || !canOverwrite()) return;
  if(isExample){fill(example,true);setMode('local');}
  const data=input();
  if(!data.text.trim()) return alertUser('请先填写动作描述。');
  if(state.mode==='ai' && !usableModel()) return settings('model');
  controller=new AbortController();
  $('notice').hidden=true;
  pending(true);
  try {
    const result=await api('convert',{...data,mode:state.mode},{signal:controller.signal});
    state.lastInput=data;
    state.edited=false;
    showResults(result);
    $('table-wrap').scrollTo(0,0);
  } catch (error) {
    if (error.name==='AbortError') toast('已停止等待转换，原结果保留');
    else alertUser(error);
    renderRows();
  } finally {
    controller=null;
    pending(false);
  }
}

function settings(tab='model') {
  openSettings(tab, async (config,key)=>{
    closePanel();
    showConfig(config);
    if(key!=='model' && state.rows.length) await recode(inputs(),state.selected,false);
    else toast('设置已保存');
  });
}

async function importFile(file) {
  if(!file || state.busy) return;
  if(!/\.(json|txt)$/i.test(file.name)) return alertUser('仅支持 TXT 或 JSON 文件。');
  if(file.size>800003) return alertUser('文件超过输入上限，请按工站分成每份不超过 20 万字符。');
  if(!state.example && $('source').value.trim() && !confirm('用文件内容替换当前输入？转换前保留已有结果。')) return;
  try {
    const text=await file.text();
    if(Array.from(text).length>200000) return alertUser('文件超过输入上限，请按工站分成每份不超过 20 万字符。');
    const format=/\.json$/i.test(file.name)?'json':'text';
    if(format==='json') JSON.parse(text);
    $('notice').hidden=true;
    const station=state.example?'':$('station').value;
    fill({station,text,format});
    save();
    $('source').focus();
    toast('已导入 '+file.name);
  } catch(error) {
    alertUser(error instanceof SyntaxError?'JSON 文件格式错误，请检查括号、引号和逗号。':error);
  }
}

function exportMenu(value) {
  $('export-list').hidden=!value;
  $('export').setAttribute('aria-expanded',String(value));
}
async function exportFile(format) {
  exportMenu(false);
  if(state.busy || (!state.rows.length && !state.excluded.length)) return;
  if(different() && !confirm('原始输入已更改。是否仍要导出当前结果表？')) return;
  pending(true);
  try{
    const blob=await api('export',{format,segments:state.segments,inputs:inputs()},{download:true});
    const name=(state.rows[0]?.station || state.segments[0]?.station || '动作明细').replace(/[\\/:*?"<>|]/g,'-');
    saveBlob(blob,'MTM-UAS_'+name+'.'+format);
  } catch(error){alertUser(error);}
  finally {pending(false);}
}

function wireWorkspace() {
  wireResults({openTrace:html=>openPanel('详细判定依据',html),edit:i=>editAction(i,recode),recode,error:alertUser});
  $('panel').oncancel=event=>{ if(state.busy) event.preventDefault(); };
  $('panel').onclick=event=>{ if(event.target.closest('[data-close],#close-dialog')&&!state.busy) closePanel(); };
  $('notice-close').onclick=()=>{$('notice').hidden=true;};
  $('example').onclick=()=> {
    if(!state.example && $('source').value.trim() && !confirm('载入示例将替换当前输入并进行本地转换。是否继续？')) return;
    convert(true);
  };
  $('clear').onclick=()=>{
    if((state.edited || !state.example) && !confirm('清空输入、转换结果和本机工作区记录？')) return;
    const station=state.example?'':$('station').value;
    fill({station,format:'text',text:''});
    state.lastInput=null;
    state.edited=false;
    state.resultMode='';
    showResults({rows:[],segments:[]});
    $('source').focus();
  };
  for(const id of ['source','station','format']) $(id).oninput=()=>{
    state.example=false;
    reflect();
    clearTimeout(saveTimer);
    $('save-status').textContent='正在保存…';
    saveTimer=setTimeout(save,250);
  };
  window.addEventListener('pagehide',save);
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
  $('local').onclick=()=>setMode('local');
  $('ai').onclick=()=>usableModel()?setMode('ai'):settings();
  $('rules-status').onclick=()=>settings('rules');
  $('model-status').onclick=()=>settings();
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
    if((event.ctrlKey || event.metaKey) && event.key==='Enter' && !event.isComposing && !$('panel').open && !state.busy){
      event.preventDefault();convert();
    }
  });
}

async function init() {
  mountIcons();
  pending(true);
  try {
    showConfig(await api('bootstrap'));
  } catch(error) {
    $('empty').querySelector('strong').textContent='加载失败，请确认服务已启动后刷新页面。';
    alertUser(error);
    return;
  }
  let restored;
  try {restored=JSON.parse(localStorage.getItem(workspaceKey));} catch { /* Storage unavailable. */ }
  pending(false);
  wireWorkspace();
  if(restored?.input && Array.isArray(restored.inputs)){
    fill(restored.input,restored.example);
    state.segments=restored.segments;
    state.lastInput=restored.lastInput;
    state.edited=restored.edited;
    state.resultMode=restored.resultMode;
    if(restored.inputs.length || state.segments?.length) {
      await recode(restored.inputs,restored.selected,false);
    } else showResults({rows:[]});
  } else {
    await convert(true);
  }
}

init();
