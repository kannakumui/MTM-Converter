// Calibration is read-only even for a damaged or partial cache. Share exactly
// the same OPFS name and block verification as a normal production load.
import manifest from './manifest.mjs';
import {cacheName,verifiedPrefix} from './storage.mjs';
export async function localWeights(report){
  const fail=()=>{throw Error('缓存不完整，已停止检测并保留原文件。请在已有模型的浏览器中打开。')};
  const start=performance.now();
  const dir=await navigator.storage.getDirectory();
  const file=await dir.getFileHandle(cacheName).catch(fail);
  const handle=await file.createSyncAccessHandle();
  try{
    if(handle.getSize()!==manifest.size)fail();
    const size=await verifiedPrefix({
      getSize:()=>handle.getSize(),read:(...args)=>handle.read(...args),truncate:fail
    },report);
    if(size!==manifest.size)fail();
  }finally{handle.close()}
  const blob=await file.getFile();
  if(blob.size!==manifest.size)fail();
  return {blob,metrics:{cacheBytes:blob.size,verifyMs:Math.round(performance.now()-start),
    downloadBytes:0,downloadMs:0}};
}
