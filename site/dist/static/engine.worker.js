// This worker executes the MTM Converter pipeline and ZEN decisions in WebAssembly.
// All dependencies are versioned with the Site. External model requests need
// explicit mode selection. Optional learning sync has its own consent boundary.
const base = new URL('../runtime/', self.location.href).href;
const startup = text => self.postMessage({phase:text});
let activeRequest = null, activeId = 0, cancelled = false;

let calibration=false,devicePolicy,lastConversionDevice;
self.notifyProgress = raw => !calibration && self.postMessage({id:activeId,progress:JSON.parse(raw)});
self.yieldConversion = () => new Promise(resolve=>setTimeout(()=>resolve(cancelled),0));
const frozen=true;
let embedded;
async function runEmbedded(job) {
  if(frozen)return {error:'本地 AI 已冻结',resident:false};
  try {
    embedded ??= await import(new URL('./embedded/manager.mjs?v=191',self.location.href).href);
    if(cancelled&&job.op!=='unload')return {cancelled:true,error:'已取消'};
    return await embedded.handle(job, event=>{
      if(!calibration)self.postMessage({id:activeId,progress:{stage:'loading',phase:3,event}});
    },devicePolicy,calibration);
  } catch {return {error:'无法载入内置推理模块，请检查浏览器和站点资源。'}}
}
async function tune(dispatch){
  const {benchmark}=await import(new URL('./embedded/benchmark.mjs',self.location.href).href);
  const original=devicePolicy;
  calibration=true;
  try{
    return await benchmark(original,{
      sessionOpen:()=>embedded?.hasWorker(),
      invoke:(op,config)=>{devicePolicy=config;return runEmbedded({op})},
      measure:async()=>{
        const response=JSON.parse(await dispatch('@measure','null'));
        return response.value;
      },
      notify:info=>self.postMessage({id:activeId,progress:{benchmark:info}}),
      cancelled:()=>cancelled
    });
  }finally{
    await runEmbedded({op:'unload'});
    calibration=false;
    devicePolicy=original;
    lastConversionDevice=null;
  }
}
self.embeddedRequest=async raw=>JSON.stringify(await runEmbedded(JSON.parse(raw)));
self.modelRequest = async (url, body, key) => {
  if(frozen)return JSON.stringify({error:'模型接口已停用'});
  if (cancelled) return JSON.stringify({cancelled:true,error:'已取消模型请求'});
  const listing = !body && url.endsWith('/models');
  const headers = listing ? {} : {'Content-Type':'application/json'};
  if(!key && new URL(url).hostname === 'api.openai.com')
    return JSON.stringify({error:'请重新输入 API Key 并保存。刷新页面或切换协议会清除当前密钥。'});
  if (key) headers.Authorization = 'Bearer ' + key;
  const controller = new AbortController();
  activeRequest = controller;
  const timer = setTimeout(() => controller.abort(),420000);
  try {
    const res = await fetch(url,{
      method:listing?'GET':'POST', headers, body:listing?undefined:body, redirect:'error', credentials:'omit', cache:'no-store',
      mode:'cors', referrerPolicy:'no-referrer', signal:controller.signal
    });
    if (!res.ok) {
      let detail;
      try {detail=(await res.json())?.error;} catch { /* Non-JSON gateway. */ }
      const tips={
        400:'请求参数不兼容，请核对下方参数和模型支持的协议。',
        401:'请核对 API Key 是否有效，并重新输入后保存。',
        403:'项目没有此项权限，或服务限制了访问。',
        404:'请核对接口地址和模型名称，可先获取模型列表。',
        429:'请检查项目额度、账单和请求频率。',
        502:'网关异常，请稍后再试。',
        503:'服务或网关暂时不可用。请稍后重试，或从模型列表选择其他模型。',
        504:'网关等待超时，请稍后重试。'
      };
      const safe=v=>typeof v==='string' ? (key?v.replaceAll(key,'[已隐藏]'):v)
        .replace(/sk-[\w-]+|Bearer\s+[^\s]+/gi,'[已隐藏]').replace(/[\x00-\x1f]+/g,' ').slice(0,280):'';
      const message=[tips[res.status] || '请检查模型服务状态。',safe(detail?.code),safe(detail?.param),safe(detail?.message)].filter(Boolean);
      const wait=res.headers.get('retry-after');
      if(wait && /^\d+$/.test(wait)) message.push('建议 '+wait+' 秒后重试。');
      const req=safe(res.headers.get('x-request-id'));
      if(req) message.push('请求 ID '+req);
      return JSON.stringify({error:'HTTP '+res.status+' · '+message.join(' ')});
    }
    const data = await res.text();
    if (data.length > 4000000) return JSON.stringify({error:'模型响应过大，请缩短输入。'});
    return JSON.stringify({body:data});
  } catch (e) {
    return JSON.stringify({cancelled,error: cancelled?'已取消模型请求':controller.signal.aborted ? '模型连接超时。' :
      '浏览器无法连接模型。请检查网络、HTTPS 证书和接口的跨域访问权限（CORS）。'});
  } finally {
    clearTimeout(timer);
    if (activeRequest===controller) activeRequest=null;
  }
};

async function readAsset(name) {
  const r = await fetch(base+name,{credentials:'same-origin'});
  if (!r.ok) throw Error(name+' HTTP '+r.status);
  return new Uint8Array(await r.arrayBuffer());
}
async function start() {
  startup('正在载入浏览器运行库，首次访问约 16 MB…');
  const deps = Promise.all([import(base+'zen.mjs'),readAsset('zen_engine_wasm_bg.wasm'),readAsset('converter.zip?v=230')]);
  importScripts(base+'pyodide.js');
  const [py,[zen,binary,app]] = await Promise.all([
    loadPyodide({indexURL:base,packages:['pydantic'],fullStdLib:false}),deps
  ]);
  startup('正在校验 MTM-UAS 规则…');
  zen.initSync({module:binary});
  self.zenMatch=(expression,facts)=>JSON.stringify(zen.evaluateExpression(expression, JSON.parse(facts)));
  py.unpackArchive(app,'zip');
  return py.runPython('from browser_api import dispatch\ndispatch');
}
let chain = Promise.resolve();
let ready, learning, currentJob;
const jobs=new Map();
const center=async()=>learning??=await import(new URL('./learning/controller.js?v=112',self.location.href).href);

async function modelAvailable(manual){
  if(frozen)return false;
  // Automatic diagnosis must not start a multi-GB download. The existing
  // consent prompt remains mandatory for explicit preparation and resumption.
  if(!manual){
    const state=await runEmbedded({op:'inspect'});
    if(state.resident)return true;
    const {default:manifest}=await import(new URL('./embedded/manifest.mjs',self.location.href).href);
    return !state.error && state.bytes===manifest.size;
  }
  const prep=await runEmbedded({op:'prepare'});
  if(prep.error && !cancelled)throw Error(prep.error);
  return !prep.error;
}

function helpers(dispatch,id){
  return {
    deviceIdentity:JSON.stringify(devicePolicy||null),
    core:async(op,payload)=>{
      const res=JSON.parse(await dispatch('@study/'+op,JSON.stringify(payload)));
      if(res.error)throw Error(res.error);
      return res.value;
    },
    progress:progress=>self.postMessage({id,progress}),
    paused:()=>!!currentJob?.paused,
    cancelled:()=>cancelled,
    modelAvailable
  };
}
async function preserve(controller,dispatch,feedback){
  const examples=JSON.parse(await dispatch('cases','null'));
  if(examples.error)throw Error(examples.error);
  return controller.archiveOld({examples:examples.value,feedback:feedback||[]});
}
const daily=['convert','retry','approve','recode'];
self.onmessage = ({data}) => {
  if ('consent' in data) {
    if(data.id===activeId){
      embedded?.consent(data.consent);
      if(currentJob?.study && !data.consent)cancelled=true;
    }
    return;
  }
  if (data.cancel) {
    const target=jobs.get(data.cancel);
    if(target)target.cancelled=true;
    if(activeId===data.cancel){cancelled=true;activeRequest?.abort();embedded?.cancel();}
    return;
  }
  const {id,path,body} = data;
  if(typeof path!=='string' || path.startsWith('@')){
    self.postMessage({id,error:'无效的操作'});return;
  }
  if(path==='learning/pause'){
    const target=[...jobs.values()].find(job=>job.long);
    if(target)target.paused=true;
    self.postMessage({id,value:!!target});
    return;
  }
  const job={study:path.startsWith('learning/'),long:/^learning\/(start|grade|regrade|removeAnswer|resume|compare|reflect|recheck|retry|auto(?:Start|Grade|Score|Resume|Retry|Exclude|Withdraw|Rollback|Delete))$/.test(path)};
  jobs.set(id,job);
  chain = chain.then(async()=>{
    devicePolicy=data.devicePolicy;
    activeId=id;currentJob=job;cancelled=!!job.cancelled;
    try {
      if(cancelled){self.postMessage({id,error:'已取消'});return}
      if(frozen && (path.startsWith('embedded/')||path==='model/check'||path==='model/list')){self.postMessage({id,error:'V2.3 模型已冻结'});return}
      if(frozen && ['convert','retry'].includes(path))Object.assign(body,{mode:'local',forceSemantic:false,useExamples:false,learningEnhanced:false});
      if(path==='embedded/reconfigure'){
        lastConversionDevice=null;
        const value=await runEmbedded({op:'unload'});
        self.postMessage({id,value});return;
      }
      if (['embedded/clear','embedded/unload','embedded/inspect','embedded/prepare'].includes(path)) {
        const value=await runEmbedded({op:path.split('/')[1]});
        self.postMessage({id,value});return;
      }
      if(['convert','retry'].includes(path)&&!body.isolated){
        const {protectSource}=await import(new URL('./bank/hint.js?v=112',self.location.href).href);
        const kind=protectSource(body.text);
        if(kind==='bank'&&body.format!=='bank')throw Error('检测到题目表，请使用标准题目表入口。');
        if((body.format==='bank'||body.inputPath==='bank')&&['ai','hybrid'].includes(body.mode))
          throw Error('题目表仅在本机处理，请选择快速转换或本地 AI。');
      }
      const restore=path==='recode'&&body?.sourceInput?.format==='bank';
      if(path.startsWith('bank/') || restore || (['convert','retry'].includes(path)&&body?.format==='bank')){
        const bank=await import(new URL('./bank/bridge.mjs?v=112',self.location.href).href);
        if(path.startsWith('bank/')){
          const value=await bank.handle(path,body);
          self.postMessage({id,value});return;
        }
        if(restore){
          try{body.sourceInput.text=await bank.sourceRows(body.sourceInput)}
          catch{body.sourceInput={}}
        }else body.text=await bank.sourceRows(body);
      }
      ready ??= start();
      const dispatch = await ready;
      if(path==='embedded/benchmark'){
        const value=await tune(dispatch);
        self.postMessage({id,value});return;
      }
      if(path==='convert' && body?.mode==='embedded'){
        // A prior worksheet cache cannot stand in for an execution on a
        // newly selected backend. Preserve the export snapshot and retries.
        const key=JSON.stringify(devicePolicy);
        if(key!==lastConversionDevice)body.refresh=true;
      }
      const ctx=helpers(dispatch,id);
      if(job.study){
        const controller=await center();
        if(path==='learning/backup' && (!body?.kind || body.kind==='all')){
          await preserve(controller,dispatch,data.feedback);
        }
        const value=await controller.handle(path.slice(9),body||{},ctx);
        self.postMessage({id,value});return;
      }
      let warning='';
      if(daily.includes(path) && body?.learningEnhanced!==false &&
          !['ai','hybrid'].includes(body?.mode) && typeof indexedDB!=='undefined'){
        try{await (await center()).sync(ctx.core)}
        catch{
          if(body)body.learningEnhanced=false;
          warning='无法读取本机学习库，本次已关闭学习增强。请检查浏览器存储。';
        }
      }
      const result=JSON.parse(await dispatch(path,JSON.stringify(body??null)));
      if(path==='convert'&&!body?.isolated&&result.value?.learning?.hits?.length&&
          !result.value.diagnostics?.cached&&!result.value.diagnostics?.cancelled){
        try{await (await center()).track(result.value.learning)}
        catch{warning='本次学习依据未能保存到本机使用记录。'}
      }
      if(path==='convert' && body?.mode==='embedded' && result.value?.diagnostics?.success &&
            !result.value.diagnostics.partialFallback && !result.value.diagnostics.cancelled)
        lastConversionDevice=JSON.stringify(devicePolicy);
      if(path==='bootstrap' || path==='rules'){
        learning?.invalidate();
        if(path==='bootstrap' && typeof indexedDB!=='undefined' && !result.error){
          try{await preserve(await center(),dispatch,data.feedback)}
          catch{warning='旧版记录未能完整归档，原资料仍保留。请检查浏览器存储。'}
        }
      }
      if(warning && !result.warning)result.warning=warning;
      self.postMessage({id,...result});
    } catch (err) {
      const label=err?.message;
      // Give the user actionable validation messages, never a Python traceback.
      const safe=(job.study||path.startsWith('bank/')||body?.format==='bank'||
        /^(检测到答案或审核列|题目表结构不完整|检测到题目表|题目表仅在本机)/.test(label)) && typeof label==='string' && /[\u4e00-\u9fff]/.test(label)
        && !label.includes('Traceback') && !label.includes('File "') && label.length<=600;
      self.postMessage({id,error: safe?label:path==='bootstrap' ?
        '浏览器运行库未能加载，请检查网络并刷新页面。建议使用新版 Chrome 或 Edge。':
        job.study?'本次处理未完成，请检查文件格式和浏览器存储，已保存的进度不会丢失。':
        '转换未完成。请核对数据格式或缩短单次输入。'});
    } finally {
      jobs.delete(id);activeId=0;currentJob=null;
    }
  });
};
