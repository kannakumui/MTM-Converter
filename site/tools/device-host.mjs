// Node 24 transport for the real model Worker. The file is opened read-only.
// A Node process has no browser page. Expose Node's shared WASM capability
// to the browser detection code; do not treat this as a browser isolation test.
import {host} from './wasm-node.mjs';
import {workerData,parentPort} from 'node:worker_threads';
import {openAsBlob,openSync,readSync,fstatSync,statfsSync,closeSync} from 'node:fs';
import {cacheName} from '../dist/static/embedded/storage.mjs';
const file=workerData.file;
globalThis.fetch=async()=>{throw Error('Network access disabled during verification')};
host();
if(!workerData.compat)globalThis.crossOriginIsolated=typeof SharedArrayBuffer==='function';
navigator.storage={
  async estimate(){
    const fs=statfsSync(file);
    return {quota:fs.blocks*fs.bsize,usage:(fs.blocks-fs.bavail)*fs.bsize};
  },
  async getDirectory(){
    return {async getFileHandle(name){
      if(name!==cacheName)throw Error('Unexpected cache key');
      return {
        getFile:()=>openAsBlob(file),
        createSyncAccessHandle(){
          const fd=openSync(file,'r');
          return {getSize:()=>fstatSync(fd).size,
            read:(b,{at})=>readSync(fd,b,0,b.length,at),close:()=>closeSync(fd)};
        }
      };
    }};
  }
};
globalThis.postMessage=data=>parentPort.postMessage(data);
await import(workerData.target);
parentPort.on('message',data=>self.onmessage({data}));
