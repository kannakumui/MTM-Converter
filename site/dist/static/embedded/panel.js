import {$,api,state,icon,alertUser} from '../common.js';
import manifest from './manifest.mjs';
import {controls,connectControls} from './controls.js';
import {diagnosticCopy,usage} from './performance.mjs';

const pref='mtm:embedded:mode:1';
const external=()=>['ai','hybrid'].includes(state.mode);
const labels={idle:'模型按需加载',probe:'正在检测设备',verify:'正在校验模型',download:'正在下载模型',
  initialize:'正在加载模型',ready:'AI 已就绪',cpu:'正在切换到 CPU',analyzing:'正在分析',fallback:'已回退至快速转换'};
let stage='idle',metrics={},caps={isolated:globalThis.crossOriginIsolated,
  sab:typeof SharedArrayBuffer==='function'},issue='',last=null,lastExecution;
export function completed(d,elapsed){
  last={ms:elapsed,route:d.cached?'相同输入的结果缓存 · 本次未推理':
    d.callCount?'模型调用 '+d.callCount+' 次'+(d.fallback?' · 结果已回退':''):
    d.fallback?'回退至快速转换':'本地快速路径 · 未调用模型'};
}
const yes=x=>x==null?'暂无':x?'可用':'不可用';
const count=n=>Number.isFinite(n)?String(n):'暂无';
const mib=n=>Number.isFinite(n)?(n/1024**2).toFixed(0)+' MiB':'暂无';
export function preferred(){
  try{return localStorage.getItem(pref)==='smart'?'embedded':'local'}catch{return 'local'}
}
export function rememberMode(mode){
  try{localStorage.setItem(pref,mode==='embedded'?'smart':'quick')}catch{}
}
export function status(){
  const button=$('model-status');
  const active=stage==='ready'&&metrics.executed;
  const name=external()?'外部 · '+state.config.model.model:active?
    (metrics.layers>0?'AI · WebGPU':'AI · CPU '+count(metrics.threads)+' 线程'):labels[stage];
  button.innerHTML=icon('dot')+'<span></span>';
  button.querySelector('span').textContent=name;
  button.title=external()?'已选外部接口，转换时会发送原文':issue||'内置 AI 设置与性能检测';
  button.classList.toggle('online',stage==='ready'&&!external());
  button.dataset.warn=String(stage==='fallback'&&!external());
}
globalThis.addEventListener?.('mtm-model',({detail:e})=>{
  if(e.caps)caps=e.caps;
  if(e.metrics)metrics=e.metrics;
  if(e.metrics?.executed)lastExecution=e.metrics;
  if(e.cleared){metrics={};lastExecution=null;last=null;rememberMode('local')}
  if(e.stage==='idle'||e.stage==='fallback')metrics={};
  if(!labels[e.stage])return;
  const changed=stage!==e.stage||issue!==(e.error||'');
  issue=e.error||'';stage=e.stage;
  if(changed||e.metrics)status();
  const resident=$('model-resident');
  if(resident&&['idle','fallback'].includes(stage)){
    resident.textContent='未加载';
    for(const id of ['model-threads','model-layers','loaded-policy']){
      const value=$(id);
      if(value)value.textContent='未加载';
    }
    $('model-release').disabled=true;
    $('model-inspect').textContent=issue||'模型未加载';
  }
});
const bytes=n=>Number.isFinite(n)?(n/1e9).toFixed(2)+' GB':'暂无';
const time=n=>!Number.isFinite(n)?'暂无':n<1000?n.toFixed(1)+' 毫秒':(n/1000).toFixed(2)+' 秒';
function rows(root,entries){
  root.replaceChildren();
  for(const [k,v,id] of entries){
    const dt=document.createElement('dt'),dd=document.createElement('dd');
    if(id)dd.id=id;
    dt.textContent=k;dd.textContent=v;root.append(dt,dd);
  }
}
function performanceFacts(){
  const p=state.performance||{},r=p.route;
  // Cached results can include old audit logs. Only a real dispatch in this
  // conversion may contribute to KV counters or inference times.
  const {attempts,totals,device}=usage(p);
  const {calls}=totals;
  const total=key=>totals[key];
  const facts=[
    ['首次候选生成 / 显示',time(p.firstGeneratedMs)+' / '+time(p.firstMs)],
    [p.partial?'本次耗时（部分完成）':'完整转换',time(p.totalMs)],
    ['本地初步解析',time(p.localMs)],
    ['缓存校验 / 模型初始化',time(total('cacheCheckMs'))+' / '+time(total('initializationMs'))],
    ['规则融合',time(p.combineMs)],
    ['文件导出',time(p.exportMs)],
    ['分析路径',p.fromCache?'完整结果缓存 · 本次未推理':r?
      '规则 '+count(r.local)+' 段 · 学习 '+count(r.learned)+' 段 · 模型 '+count(r.model)+' 段':'暂无'],
    ['上次转换实跑',device?.executed?[device.backend,count(device.threads)+' 线程',count(p.inferred)+' 段',
       count(p.modelEvents)+' 个原文事件'].join(' · '):p.mode==='embedded'?'无推理回执':'未用内置模型'],
    ['上次转换显卡层数',device?.executed?count(device.layers)+' 层':'本次未执行'],
    ['复用已审经验',p.fromCache?'整表复用':r?count(r.learned)+' 段免推理 · '+count(p.learningHits)+' 条经验命中':'暂无'],
    ['模型调用',count(calls)],
    ['未完成 / 已阻断',Number.isFinite(p.failed)?p.failed+' 段 / '+count(p.blocked)+' 行':'暂无'],
    ['回退或失败原因',p.reason||'暂无']
  ];
  if(p.restored&&!p.fromCache)facts.push(['局部重试','重试 '+count(p.requested)+' 段 · 保留 '+p.restored+' 段']);
  if(calls>0&&p.mode==='embedded'){
    facts.push(
      ['输入 / 输出 Token',count(total('inputTokens'))+' / '+count(total('outputTokens'))],
      ['KV 复用 / 重算 Token',count(total('reusedTokens'))+' / '+count(total('computedTokens'))],
      ['Prefill / Decode',time(total('prefillMs'))+' / '+time(total('decodeMs'))]
    );
    attempts.forEach((s,i)=>facts.push(['第 '+(i+1)+' 次调用',[
      s.executed?s.backend:'推理设备暂无验证',s.executed&&s.threads?s.threads+' 线程':'',time(s.ms),
      '输入 '+count(s.inputTokens)+' · 输出 '+count(s.outputTokens)+' Token',
      'KV 复用 '+count(s.reusedTokens)+' · 重算 '+count(s.computedTokens)+' Token',
      'Prefill '+time(s.prefillMs)+' / Decode '+time(s.decodeMs),
      s.truncated?'输出达到长度上限':'',s.error||s.fallbackReason
    ].filter(Boolean).join(' · ')]));
  }
  rows($('conversion-facts'),facts);
}
export async function modelPanel(){
  const root=$('setting-body');
  root.innerHTML='<div class="embedded-settings">'+controls()+
    '<details id="device-advanced"><summary>高级信息与诊断</summary>'+
    '<div class="device-more"><div class="device-line"><h3>最近转换诊断</h3>'+
    '<button type="button" class="link" id="copy-metrics">复制性能诊断</button></div>'+
    '<span id="copy-result" role="status"></span>'+
    '<textarea id="copy-manually" hidden readonly rows="5" aria-label="可复制的匿名性能指标"></textarea>'+
    '<dl id="conversion-facts"></dl>'+
    '<details><summary>设备与运行记录</summary><dl id="model-facts"></dl></details>'+
    '<details><summary>模型与缓存</summary><h3>Qwen3-4B-Instruct-2507</h3>'+
    '<p id="model-inspect" role="status">正在检查本机存储…</p>'+
    '<p>卸载只释放内存，保留已缓存的文件。</p>'+
    '<div class="device-maintenance"><button id="model-release" disabled>卸载模型</button>'+
    '<button id="model-delete" disabled>清除模型缓存</button></div></details>'+
    '<p id="cpu-option" hidden></p></div></details></div>';
  performanceFacts();
  const note=$('model-inspect');
  const copy=$('copy-metrics'),result=$('copy-result'),manual=$('copy-manually');
  copy.onclick=async()=>{
    const text=diagnosticCopy(state.performance||{},caps);
    try{
      await navigator.clipboard.writeText(text);
      manual.hidden=true;
      result.textContent='已复制，不含原文或账号信息';
    }catch{
      manual.value=text;
      manual.hidden=false;
      manual.focus();
      manual.select();
      result.textContent='浏览器未允许直接复制，请按 Ctrl+C';
    }
  };
  const show=async()=>{
    try{
      const report=await api('embedded/inspect');
      if(root!==$('setting-body'))return;
      const c=caps=report.caps||caps;
      const m=report.resident?report.metrics||{}:{};
      const execution=m.executed?m:lastExecution;
      const ready=report.resident===true;
      note.textContent=report.error||[ready?'已载入内存':'未加载',bytes(report.bytes)+' / 2.50 GB'].join(' · ');
      updateControls(report);
      const facts=$('model-facts');if(!facts||!note.isConnected)return;
      rows(facts,[
        ['模型权重','Q4_K_M · SHA-256 '+manifest.sha256.slice(0,8)+'…'],
        ['运行库','wllama 4.1.0'+(m.runtimeVersion?' · llama.cpp '+m.runtimeVersion:' · 载入时核对构建')],
        ['磁盘缓存',bytes(report.bytes)+' / 2.50 GB'+(report.bytes===manifest.size?' · '+(ready?'已校验':'载入时校验'):'')],
        ['内存常驻',report.error?'暂无':ready?'已加载':'未加载','model-resident'],
        ['最近一次转换',last?time(last.ms)+' · '+last.route:'暂无'],
        ['最近使用的设备',execution?execution.backend+' · '+execution.threads+' 线程 · 显卡 '+execution.layers+' 层':'尚无推理回执'],
        ['模型当前配置',ready?(m.selectedMode==='hybrid'?'CPU + 显卡':'仅 CPU')+
          ' · '+(m.selectedThreads?m.selectedThreads+' 线程':'线程自动')+(m.selectedLayers?' · 显卡 '+m.selectedLayers+' 层':''):'未加载','loaded-policy'],
        ['当前显卡层数',m.layers==null?'未加载':m.layers+' 层'+(m.weightMiB?' · 权重 '+m.weightMiB+' MiB':''),'model-layers'],
        ['CPU 实际线程',ready&&m.executed?m.threads+' 线程 · wllama 报告'+(m.multi?' · 多线程':''):'尚未实际推理','model-threads'],
        ['CPU 线程计划',c.threads?c.threads+' 线程'+(c.logical?' · 浏览器报告 '+c.logical+' 个逻辑处理器':''):'暂无'],
        ['启动时 CPU 压力',({nominal:'正常',fair:'适中',serious:'较高',critical:'很高'})[c.pressure]||'暂无'],
        ['上下文 / 批大小',m.contextSize?m.contextSize+' Token / '+count(m.batch)+' · 微批 '+count(m.ubatch):'暂无'],
        ['回退记录',m.gpuFallback?'GPU 回退至 CPU':m.gpuReduced?'已减少 GPU 层数':m.threadFallback?'线程数已降低':m.backend?'未发生':'尚未运行'],
        ['限制与原因',m.fallbackReason||[c.threadReason,c.gpuReason].filter(Boolean).join(' · ')||'未报告限制'],
        ['最近载入',m.backend?'校验 '+time(m.verifyMs)+' · 初始化 '+time(m.initMs)+(m.downloadBytes?' · 下载 '+time(m.downloadMs):' · 复用磁盘缓存'):'尚未运行'],
        ['最近一批推理',m.executed?time(m.ms)+' · 输入 '+count(m.inputTokens)+' / 输出 '+count(m.outputTokens)+' Token'+(m.truncated?' · 输出截断':''):'暂无'],
        ['KV 前缀',m.executed?'复用 '+count(m.reusedTokens)+' · 重算 '+count(m.computedTokens)+' Token':'暂无'],
        ['Prefill / Decode',time(m.prefillMs)+' / '+time(m.decodeMs)],
        ['WebGPU API',yes(c.webgpu)],
        ['适配器',c.preferGPU?(ready?c.adapterName||yes(c.adapter):'加载时检测'):'仅 CPU，未探测'],
        ['GPU 设备',c.device?'检测时创建成功':c.gpuReason||'未验证'],
        ['FP16 / 试分配',yes(c.f16)+' / '+yes(c.allocated)],
        ['缓冲 / 绑定上限',mib(c.maxBuffer)+' / '+mib(c.maxBinding)],
        ['初始 GPU 预算',c.gpu?c.layerTarget+' 层 · 估计 '+c.estimatedMiB+' MiB':'未启用'],
        ['跨源隔离',c.isolated==null?'未验证':'crossOriginIsolated = '+c.isolated],
        ['SharedArrayBuffer',yes(c.sab)+' · 传递 '+yes(c.share)],
        ['Worker / WASM 原子指令',yes(c.worker)+' / '+yes(c.wasmThreads)],
        ['WASM 共享内存',yes(c.shared)],
        ['SIMD / JSPI',yes(c.simd&&c.relaxed)+' / '+yes(c.jspi)],
        ['浏览器可用空间',bytes(c.available)]
      ]);
      $('open-direct').hidden=true;
      $('cpu-option').hidden=true;
      const cpu=$(window.top!==window||location.pathname==='/compat'||c.isolated===false?'open-direct':'cpu-option');
      const compat=location.pathname==='/compat';
      const framed=window.top!==window;
      cpu.hidden=false;
      cpu.textContent=framed?'内嵌窗口可能限制多线程。':compat?'已启用兼容模式。':
        c.isolated===false?'浏览器未启用跨源隔离。':'若页面加载异常，可切换模式。';
      const link=document.createElement('a');
      link.href=framed||compat?'/':'/compat';
      link.textContent=framed?'在浏览器中打开':compat?'返回自动模式':'打开兼容模式';
      if(framed){
        link.target='_blank';
        link.rel='noopener';
        if(ready)link.addEventListener('click',()=>{action('unload')});
      }else{
        // Same tab: release its existing Web Lock naturally on navigation.
        link.onclick=event=>{
          if(!confirm('同站切换会重载页面，保留本机模型缓存和工作表。临时密钥需重新输入。'))event.preventDefault();
        };
      }
      if(framed||compat||c.isolated!==false)cpu.append(link);
      $('model-release').disabled=!ready;
      $('model-delete').disabled=!report.bytes;
    }catch(e){alertUser(e)}
  };
  const action=async op=>{
    if(op==='clear'&&!confirm('仅删除此站点缓存的 4B 模型。再次使用时需要重新下载，工序记录和案例会保留。'))return;
    try{
      const res=await api('embedded/'+op);
      if(res.error)throw Error(res.error);
      if(op==='clear')await api('forget');
      await show();
    }catch(e){alertUser(e)}
  };
  const updateControls=connectControls(root,show);
  $('model-release').onclick=()=>action('unload');
  $('model-delete').onclick=()=>action('clear');
  await show();
}
