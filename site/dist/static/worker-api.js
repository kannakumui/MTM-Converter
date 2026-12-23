import {saveSettings,recover,logs} from './learning/library.js';

const prefsKey='mtm-converter:preferences:rc1';
const waiting=new Map();
let worker, counter=0, warning='';
function getEngine(){
  if (worker) return worker;
  worker = new Worker(new URL('./engine.worker.js?v=230',import.meta.url),{name:'MTM-UAS'});
  worker.onmessage = async ({data})=>{
    if(data.modelState){
      window.dispatchEvent(new CustomEvent('mtm-model',{detail:data.modelState}));
      return;
    }
    if(data.phase){
      const label=document.querySelector('#empty strong');
      if(label) label.textContent=data.phase;
      return;
    }
    const call=waiting.get(data.id);
    if (!call) return;
    if(data.progress?.event?.stage==='authorize'){
      const {need,total}=data.progress.event;
      const size=(need/1e9).toFixed(2);
      const answer=confirm('启用本机 AI 需要从 Hugging Face '+(need===total?'下载':'继续下载')+
        '约 '+size+' GB 的模型权重。校验后保存在当前浏览器。动作原文不会上传。\n\n选择“确定”开始，选择“取消”使用快速转换。');
      worker.postMessage({id:data.id,consent:answer});
      return;
    }
    if(data.progress){call.progress?.(data.progress);return;}
    waiting.delete(data.id);
    call.detach();
    if(data.error) return call.reject(new Error(data.error));
    if(data.warning) warning=data.warning;
    if(data.settings) {
      try { await saveSettings(prefsKey, data.settings); }
      catch { warning='当前浏览器无法保存设置，刷新后需重新设置。'; }
    }
    if(call.download){
      call.resolve(new Blob([data.value],{type:call.download==='csv'?'text/csv;charset=utf-8':'application/json;charset=utf-8'}));
    } else call.resolve(data.value);
  };
  worker.onerror=()=>{
    for(const call of waiting.values()) {
      call.detach();
      call.reject(new Error('无法启动浏览器转换引擎，请刷新页面重试。'));
    }
    waiting.clear();
    worker.terminate();
    worker=null;
  };
  return worker;
}
export function preferenceNotice() {
  const message=warning;
  warning='';
  return message;
}
export async function api(path,body,{signal,progress,download}={}) {
  if(path==='bootstrap'){
    try {body=JSON.parse(localStorage.getItem(prefsKey)||'{}') || {};}
    catch { body={}; warning='未能恢复设置，已使用内置参数。'; }
    try {await recover(body)}
    catch {warning='未能读取浏览器资料库，旧设置保留。请检查存储空间。'}
  }
  if(['convert','retry','recode','approve'].includes(path)){
    body={...body,learningEnhanced:false};
  }
  const archive=path==='bootstrap'||path==='learning/backup';
  const feedback=archive?logs():undefined;
  return new Promise((resolve,reject)=>{
    const engine=getEngine();
    const id=++counter;
    const abort=()=>{
      engine.postMessage({cancel:id});
      if(waiting.has(id) && (path==='convert'||path==='retry'||path.startsWith('learning/'))) return;
      waiting.delete(id);
      reject(new DOMException('取消','AbortError'));
    };
    if(signal?.aborted) return abort();
    signal?.addEventListener('abort',abort,{once:true});
    waiting.set(id,{resolve,reject,progress,download:download?body.format:'',detach:()=>signal?.removeEventListener('abort',abort)});
    engine.postMessage({id,path,body,feedback,devicePolicy:null});
  });
}
