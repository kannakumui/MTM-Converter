// Node 24+ test host for the shipped browser WebAssembly, with local disk assets.
// Only translates Worker transport. Never replaces tokenization, logits or generation.
import {Worker as Thread} from 'node:worker_threads';
import {readFile} from 'node:fs/promises';
import {resolveObjectURL} from 'node:buffer';
import {openAsBlob} from 'node:fs';
// Emscripten creates additional dedicated Workers for pthreads. Load the
// runtime's own Blob in each real Node worker, sharing the supplied WASM memory.
function nestedWorker(url,options){
  const body=resolveObjectURL(url);
  if(!body)throw Error('Expected a pthread Worker blob');
  const prefix=[
    'import {parentPort as mtmPort} from "node:worker_threads";',
    'globalThis.process=undefined;globalThis.self=globalThis;',
    'self.location=new URL("file:///wllama-pthread.js");',
    'self.WorkerGlobalScope=Object;self.WorkerNavigator=navigator.constructor;',
    'self.name='+JSON.stringify(options.name)+';',
    'self.postMessage=(m,t)=>mtmPort.postMessage(m,t);',
    'const mtmEvents=new EventTarget();',
    'self.addEventListener=mtmEvents.addEventListener.bind(mtmEvents);self.removeEventListener=mtmEvents.removeEventListener.bind(mtmEvents);',
    'mtmPort.on("message",data=>{mtmEvents.dispatchEvent(new MessageEvent("message",{data}));self.onmessage?.({data})});'
  ].join('');
  let running;
  const thread=body.text().then(code=>{
    const worker=new Thread(new URL("data:text/javascript;base64,"+Buffer.from(prefix+code).toString('base64')));
    worker.on("message",data=>this.onmessage?.({data}));
    worker.on("error",error=>this.onerror?.(error));
    running=worker;
    return worker;
  });
  // Native pthread_create can wait synchronously after sending the run command.
  this.postMessage=(data,transfer)=>running?running.postMessage(data,transfer):thread.then(w=>w.postMessage(data,transfer));
  this.terminate=()=>thread.then(w=>w.terminate());
}
export function host(){
  globalThis.self=globalThis;
  self.location=new URL(import.meta.url);
  const before=self.fetch;
  self.fetch=async (path,opts)=>{
    if(String(path).startsWith('file:') && String(path).endsWith('.wasm'))
      return new Response(await readFile(new URL(path)),{headers:{'Content-Type':'application/wasm'}});
    return before(path,opts);
  };
  globalThis.Worker=class {
    constructor(url){
      const blob=resolveObjectURL(url);
      if(!blob)throw Error('Expected wllama Worker blob');
      this.thread=blob.text().then(code=>{
        const pre=`import {parentPort,Worker as Thread} from "node:worker_threads";
          import {resolveObjectURL} from "node:buffer";
          globalThis.Worker=(${nestedWorker.toString()});
          globalThis.process=undefined;
          globalThis.self=globalThis;
          self.location=new URL("file:///wllama-worker.js");
          self.postMessage=(m,t)=>parentPort.postMessage(m,t);
          self.onmessage=null;
          const listeners=new EventTarget();self.addEventListener=listeners.addEventListener.bind(listeners);self.removeEventListener=listeners.removeEventListener.bind(listeners);
          self.WorkerGlobalScope=Object;
          self.WorkerNavigator=navigator.constructor;
          self.importScripts=()=>{throw Error('unexpected import')};
          parentPort.on("message",data=>self.onmessage({data}));
        `;
        const worker=new Thread(new URL("data:text/javascript;base64,"+Buffer.from(pre+code).toString('base64')));
        worker.on("message",data=>this.onmessage?.({data}));
        worker.on("error",error=>this.onerror?.(error));
        return worker;
      });
    }
    postMessage(m,t){this.thread.then(w=>w.postMessage(m,t))}
    terminate(){this.thread.then(w=>w.terminate())}
  };
}
export async function weight(path){
  return openAsBlob(path);
}
