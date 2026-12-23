import model from './manifest.mjs';
export const cacheName='mtm-qwen-'+model.sha256+'.gguf';
const root=()=>navigator.storage.getDirectory();
const hex=b=>Array.from(new Uint8Array(b),n=>n.toString(16).padStart(2,'0')).join('');
const verify=async(offset,b)=>hex(await crypto.subtle.digest('SHA-256',b))===model.hashes[offset/model.block];
const fail=message=>{throw new Error(message)};

export async function cacheSize(){
  try{return (await (await (await root()).getFileHandle(cacheName)).getFile()).size}
  catch(e){if(e.name==='NotFoundError')return 0;return null}
}
export async function clearCache(){
  try{await (await root()).removeEntry(cacheName)}
  catch(e){if(e.name!=='NotFoundError')throw e}
}

// A completed block is trusted only if its SHA-256 matches the manifest derived
// from the pinned LFS file. Never materialize a multi-GB ArrayBuffer.
export async function verifiedPrefix(handle,report){
  const size=Math.min(handle.getSize(),model.size);
  const buffer=new Uint8Array(model.block);
  let offset=0;
  while(offset<size){
    const n=Math.min(model.block,model.size-offset);
    const chunk=buffer.subarray(0,n);
    if(offset+n>size || handle.read(chunk,{at:offset})!==n || !(await verify(offset,chunk)))break;
    offset+=n;
    report('verify',offset);
  }
  if(handle.getSize()!==offset)handle.truncate(offset);
  return offset;
}

export async function download(handle,offset,report){
  const controller=new AbortController();
  const timeout=()=>setTimeout(()=>controller.abort(),90000);
  let timer=timeout();
  const pulse=()=>{clearTimeout(timer);timer=timeout()};
  const buffer=new Uint8Array(model.block);
  try{
    while(offset<model.size){
      const end=Math.min(model.size,offset+4*model.block)-1;
      const response=await fetch(model.url,{
        mode:'cors',credentials:'omit',cache:'no-store',referrerPolicy:'no-referrer',
        headers:{Range:'bytes='+offset+'-'+end},signal:controller.signal
      });
      if(!response.ok)fail('模型下载失败，资源服务器返回 HTTP '+response.status+'。请核对企业网络访问权限。');
      const full=response.status===200;
      const until=full?model.size:end+1;
      if(!full && (response.status!==206 || response.headers.get('content-range')!=='bytes '+offset+'-'+end+'/'+model.size))
        fail('资源服务器返回的分段范围不符，已保留通过校验的部分。');
      if(full && offset!==0)fail('资源服务器未支持断点续传。可在高级设置中清除未完成的缓存后重试。');
      if(!response.body)fail('模型下载没有可读取的数据流。');
      const reader=response.body.getReader();
      let filled=0;
      for(;;){
        const {value,done}=await reader.read();
        if(done)break;
        pulse();
        if(offset+filled+value.byteLength>until)fail('下载内容超过预期大小，已停止。');
        for(let p=0;p<value.byteLength;){
          const length=Math.min(model.block,model.size-offset);
          const n=Math.min(length-filled,value.byteLength-p);
          buffer.set(value.subarray(p,p+n),filled);
          p+=n;filled+=n;
          if(filled===length){
            const block=buffer.subarray(0,length);
            if(!await verify(offset,block))fail('模型分块完整性校验失败，请检查网络或代理返回内容后重试。');
            if(handle.write(block,{at:offset})!==length)fail('模型缓存写入不完整，请检查可用空间。');
            offset+=filled;filled=0;
            report('download',offset);
            if(offset%(4*model.block)===0)handle.flush();
          }
        }
      }
      if(filled!==0 || offset!==until)fail('下载意外中断，再次尝试会从已校验的位置继续。');
    }
    handle.flush();
  }catch(e){
    if(controller.signal.aborted)fail('模型下载连续 90 秒没有响应。已保留完整分块。');
    if(e.name==='TypeError')fail('浏览器无法读取 Hugging Face 或其文件分发端，请检查网络、企业代理和跨域策略。');
    throw e;
  }finally{clearTimeout(timer);controller.abort()}
}

export async function getWeights(report,authorize){
  const start=performance.now();
  const folder=await root();
  const file=await folder.getFileHandle(cacheName,{create:true});
  if(!file.createSyncAccessHandle)fail('浏览器缺少 OPFS 文件写入能力，请使用新版 Edge 或 Chrome。');
  const h=await file.createSyncAccessHandle();
  let prefix,downloadMs=0,verifyMs=0;
  try{
    prefix=await verifiedPrefix(h,report);
    verifyMs=Math.round(performance.now()-start);
    if(prefix<model.size){
      const {usage,quota}=await navigator.storage.estimate();
      const need=model.size-prefix;
      if(Number.isFinite(quota-usage) && quota-usage<need+64*1024**2)
        fail('浏览器缓存空间不足，模型还需要约 '+(need/1e9).toFixed(2)+' GB。请释放空间后重试。');
      if(!await authorize(need))fail('已暂缓下载，当前仅用快速解析。');
      report('download',prefix);
      const t=performance.now();
      await download(h,prefix,report);
      downloadMs=Math.round(performance.now()-t);
    }
  }finally{h.close()}
  const blob=await file.getFile();
  if(blob.size!==model.size)fail('缓存大小异常，请重试校验。');
  return {blob,metrics:{verifyMs,downloadMs,cacheBytes:blob.size,downloadBytes:blob.size-prefix}};
}
