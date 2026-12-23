import {$,api,icon,escape as h,alertUser} from '../common.js';
import {currentDevice,lastTest,persistDevice} from './preferences.mjs';
import {policy,samePolicy,threadOptions,threadLimit} from './config.mjs';
import manifest from './manifest.mjs';

const modeName=mode=>mode==='hybrid'?'CPU + 显卡':'仅 CPU';
const label=c=>modeName(c.mode)+' · '+(c.threads?c.threads+' 线程':'自动分配');
const sec=ms=>Number.isFinite(ms)?(ms/1000).toFixed(2)+' 秒':'—';

export const controls=()=>`
  <section class="device-setup" aria-labelledby="device-title">
    <div class="device-line">
      <h3 id="device-title">当前配置</h3>
      <button class="link" id="reset-device">恢复默认</button>
    </div>
    <div class="device-line device-pick">
      <div class="mode-switch" role="group" aria-label="推理设备">
        <button id="cpu-only" aria-pressed="true">仅 CPU</button>
        <button id="with-gpu" aria-pressed="false">CPU + 显卡</button>
      </div>
      <div class="device-line thread-setting">
        <span id="thread-label"></span>
        <button class="link" id="adjust-device" disabled aria-controls="manual-device" aria-expanded="false">手动调整</button>
      </div>
    </div>
    <form id="manual-device" hidden>
      <label class="field">CPU 线程数<select id="cpu-threads"></select></label>
      <label id="layer-field" class="field">显卡层数<select id="gpu-layers">
        <option value="0">自动分配</option>
        ${Array.from({length:36},(_,i)=>'<option value="'+(i+1)+'">'+(i+1)+' 层</option>').join('')}
      </select></label>
      <div class="manual-buttons"><button type="button" id="manual-cancel">取消</button>
        <button type="submit" id="apply-device" class="device-apply">应用配置</button></div>
    </form>
    <p id="device-warning" role="status" hidden></p>
    <p id="open-direct" hidden></p>
    <div class="tune-line">
      <button type="button" id="tune-device" class="primary" disabled>${icon('ai')}一键检测最佳配置</button>
      <span id="test-scope">正在检查本机模型…</span>
      <button type="button" id="stop-test" hidden>取消检测</button>
    </div>
    <p id="test-state" role="status" aria-live="polite" aria-atomic="true"></p>
    <details id="test-history" hidden><summary>查看检测结果</summary>
      <div id="test-results"></div>
    </details>
  </section>`;

function renderResults(test){
  const section=$('test-history');
  section.hidden=!test?.results?.length;
  if(section.hidden)return;
  const when=new Date(test.timestamp).toLocaleString('zh-CN',{hour12:false});
  $('test-results').innerHTML=`
    <p>${h(when)} · 取放、按键与目检 · 每组使用相同的内置示例</p>
    <div class="tune-data" role="region" aria-label="各配置检测结果" tabindex="0">
      <table><thead><tr><th scope="col">配置</th><th scope="col">输入理解</th>
      <th scope="col">输出生成</th><th scope="col">完整转换</th><th scope="col">模型加载</th></tr></thead>
      <tbody>${test.results.map(r=>`<tr>
        <th scope="row">${h(label(r.config))}${r.layers?' · '+h(r.layers)+' 层':''}${samePolicy(r.config,test.winner)?'<strong>已选用</strong>':''}</th>
        ${r.error?'<td colspan="4">'+h(r.error)+'</td>':'<td>'+sec(r.prefillMs)+'</td><td>'+sec(r.decodeMs)+'</td><td>'+sec(r.elapsedMs)+'</td><td>'+sec(r.initMs)+'</td>'}
        </tr>`).join('')}</tbody></table>
    </div>
    <p>按模型加载后的完整转换耗时选优。校验与加载单独计时。${test.reason?h(test.reason):''}</p>`;
}

// The settings dialog owns the task. Close, Escape, a cross-tab change or
// explicit cancellation all terminate it before a new preference can be saved.
let activePanel;
window.addEventListener('mtm-device-change',()=>activePanel?.sync());
export function connectControls(root,inspect){
  let controller,changing=false,available=false,report={},last=lastTest();
  const panel=$('panel'), test=$('tune-device'), cancel=$('stop-test');
  const manual=$('manual-device'),adjust=$('adjust-device'),message=$('test-state');
  const threads=$('cpu-threads'),layers=$('gpu-layers');
  const current=()=>panel.open&&root===$('setting-body');
  const buttons=['cpu-only','with-gpu','reset-device','adjust-device','apply-device','model-release','model-delete'];
  function lock(busy){
    changing=busy;
    for(const id of buttons)$(id).disabled=busy;
    for(const tab of panel.querySelectorAll('button[data-tab]'))tab.disabled=busy;
    test.disabled=busy||!available;
    cancel.hidden=!controller;
    test.hidden=!!controller;
    $('device-advanced').inert=busy;
    $('test-history').hidden=busy||!last?.results?.length;
    if(!busy){
      adjust.disabled=!report.caps;
      $('model-release').disabled=!report.resident;
      $('model-delete').disabled=!report.bytes;
    }
  }
  function edit(show,restoreFocus=false){
    manual.hidden=!show;
    adjust.setAttribute('aria-expanded',String(show));
    test.disabled=show||!available||changing;
    if(show){
      const config=currentDevice(),limit=threadLimit(report.caps||{});
      const list=threadOptions.map(n=>{
        const item=new Option(n?n+' 线程'+(n>limit?'（不可用）':''):'自动分配',String(n));
        item.disabled=n>limit;
        return item;
      });
      threads.replaceChildren(...list);
      threads.value=String(config.threads<=limit?config.threads:0);
      $('layer-field').hidden=config.mode!=='hybrid';
      layers.value=String(config.layers);
      threads.focus();
    }else if(restoreFocus)adjust.focus();
  }
  function draw(){
    const config=currentDevice(),gpu=config.mode==='hybrid',c=report.caps||{};
    adjust.disabled=changing||!report.caps;
    const m=report.resident?report.metrics:null;
    const warn=$('device-warning');
    $('cpu-only').setAttribute('aria-pressed',String(!gpu));
    $('with-gpu').setAttribute('aria-pressed',String(gpu));
    $('thread-label').textContent=(config.threads?config.threads+' 线程':'自动分配线程')+
      (config.layers?' · 显卡 '+config.layers+' 层':'');
    const limited=c.isolated===false;
    const incompatible=gpu && (c.webgpu===false || c.jspi===false);
    const disabled=c.threaded===false||!c.logical;
    const warning=report.error || m?.fallbackReason || (incompatible?
      '此浏览器不支持当前显卡模式，将使用 CPU。':limited?
      '当前窗口仅支持单线程。':disabled&&c.threadReason?c.threadReason:
      config.threads>threadLimit(c)?'当前设备无法使用全部所选线程，运行时会自动减少。':'');
    warn.hidden=!warning;
    warn.textContent=warning;
    available=report.bytes===manifest.size&&!report.error;
    $('test-scope').textContent=available?
      (gpu&&!incompatible?'对比纯 CPU 和混合模式':'仅测试 CPU')+'，自动保存最快配置。可能需要几分钟。':
      report.error?'请检查本站存储权限后重新打开设置。':'请在已有模型的浏览器打开。首次使用可先运行本地 AI 转换。';
    test.disabled=changing||!available||!manual.hidden;
    renderResults(last);
  }
  async function save(next,reportToKeep=null){
    const stored=persistDevice(next,reportToKeep);
    last=reportToKeep;
    const res=await api('embedded/reconfigure');
    if(res.error)throw Error(res.error);
    return stored?'':' 浏览器未允许保存，仅本页生效。';
  }
  async function change(next,reset=false){
    if(changing)return;
    edit(false);
    if(!reset&&samePolicy(next,currentDevice())){adjust.focus();return}
    lock(true);
    try{
      const note=await save(next);
      if(current()){
        message.textContent=(reset?'已恢复默认配置，保留本机模型。':'已应用，下一次本地 AI 转换生效。')+note;
        await inspect();
      }
    }catch(error){if(current())alertUser(error)}
    finally{if(current()){lock(false);draw();adjust.focus()}}
  }
  async function tune(){
    if(changing || !available)return;
    const initial=currentDevice();
    controller=new AbortController();
    lock(true);
    cancel.focus();
    $('test-history').open=false;
    message.textContent='正在准备内置示例…';
    $('test-scope').textContent='只使用本机已缓存的模型。';
    const progress=({benchmark:b})=>{
      if(!current()||!b||controller?.signal.aborted)return;
      message.textContent=b.phase==='verify'?'正在校验本机模型…':
        b.index+' / '+b.total+'　'+label(b.config)+' · '+
        ({load:'正在加载',measure:'正在转换',checked:b.result?.error?'已跳过':'已完成'})[b.phase];
    };
    try{
      const result=await api('embedded/benchmark',{}, {signal:controller.signal,progress});
      if(!current())return;
      if(result.cancelled||controller.signal.aborted||!samePolicy(initial,currentDevice())){
        message.textContent='已取消检测，保留当前配置。';
      }else if(!result.winner){
        last=result;
        message.textContent=result.error||'检测未完成，已保留原配置。';
      }else{
        const best=result.results.find(r=>!r.error && samePolicy(r.config,result.winner));
        if(!best || (initial.mode==='cpu' && best.config.mode!=='cpu'))
          throw Error('检测结果与当前模式不一致，已保留原配置。');
        cancel.disabled=true;
        const note=await save(result.winner,result);
        const skipped=result.results.some(row=>row.error);
        message.textContent='已选用 '+label(result.winner)+'，示例耗时 '+sec(best.elapsedMs)+'。'+
          (result.reason?' 本次未能测试显卡。':skipped?' 部分配置未通过，请查看结果。':'')+note;
      }
    }catch(err){
      if(current())message.textContent=controller.signal.aborted?'已取消检测，保留当前配置。':err.message;
    }finally{
      controller=null;
      if(current()){
        cancel.disabled=false;
        await inspect();
        if(current()){lock(false);draw();test.focus()}
      }
    }
  }
  const abort=()=>controller?.abort();
  panel.addEventListener('close',()=>{
    abort();
    if(activePanel===connection)activePanel=null;
  },{once:true});
  const connection=activePanel={sync:()=>{
    if(!current())return;
    if(controller)abort();
    last=lastTest();edit(false);
    message.textContent='本机配置已在其他页面更改。';
    inspect();
  }};
  function switchMode(mode){
    const prev=currentDevice();
    if(prev.mode!==mode)change({...prev,mode,layers:0});
  }
  $('cpu-only').onclick=()=>switchMode('cpu');
  $('with-gpu').onclick=()=>switchMode('hybrid');
  $('reset-device').onclick=()=>change(policy(),true);
  adjust.onclick=()=>edit(manual.hidden,!manual.hidden);
  $('manual-cancel').onclick=()=>edit(false,true);
  manual.onsubmit=e=>{
    e.preventDefault();
    const prev=currentDevice();
    change({...prev,threads:Number(threads.value),layers:prev.mode==='hybrid'?Number(layers.value):0});
  };
  test.onclick=tune;
  cancel.onclick=abort;
  return data=>{if(current()){report=data;draw()}};
}
