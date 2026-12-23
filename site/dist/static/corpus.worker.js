// Private parser worker. Only requests the existing, same-site Python runtime.
// It has no model client, key or company service URL.
const runtime = new URL('../runtime/', self.location.href).href;
let py, documents, known, items, waiting, index = 0;

async function start(files, hashes) {
  items = files;
  importScripts(runtime + 'pyodide.js');
  const payload = fetch(runtime + 'converter.zip').then(response => {
    if (!response.ok) throw new Error('读取语料解析器失败');
    return response.arrayBuffer();
  });
  py = await loadPyodide({indexURL:runtime});
  py.unpackArchive(new Uint8Array(await payload), 'zip');
  // Run only this standard-library parser, without instantiating the analysis engine.
  py.runPython("import runpy\nread_file = runpy.run_path('mtm/corpus.py')['read_file']");
  py.globals.set('hashes',JSON.stringify(hashes));
  known = py.runPython('set(__import__("json").loads(hashes))');
  documents = py.globals.get('read_file');
  py.FS.mkdir('/input');
  await next();
}

async function mountFile(file) {
  const fs = py.FS;
  if (fs.filesystems.WORKERFS) {
    fs.mount(fs.filesystems.WORKERFS, {blobs:[{name:'doc',data:file}]}, '/input');
    return () => fs.unmount('/input');
  }
  if (file.size > 192 * 1024 * 1024) throw new Error('浏览器内存读取上限为 192 MiB，请分批导入');
  fs.writeFile('/input/doc', new Uint8Array(await file.arrayBuffer()));
  return () => fs.unlink('/input/doc');
}

// Wait for acknowledgement after each member so IndexedDB writes cannot lag behind.
async function next() {
  while (index < items.length) {
    const file = items[index], name = file.webkitRelativePath || file.name;
    try {
      if (!waiting) {
        postMessage({type:'progress',index,name});
        const release = await mountFile(file);
        waiting = {release};
        waiting.iterator = documents('/input/doc', name, known);
      }
      const record = waiting.iterator.next();
      if (!record.done) {
        postMessage({type:'member',index,record:JSON.parse(record.value)});
        return;
      }
    } catch (error) {
      postMessage({type:'member',index,record:{name,status:'未解析',notes:[error.message],rows:[]}});
      advance();
      return;
    }
    advance();
  }
  postMessage({type:'done'});
}

function advance() {
  waiting?.iterator?.destroy();
  waiting?.release();
  waiting = null;
  index++;
}

self.onmessage = async ({data}) => {
  try {
    if (data.type === 'start') await start(data.files,data.hashes);
    if (data.type === 'next') await next();
  } catch (error) {
    postMessage({type:'error',message:String(error.message || error).slice(-250)});
  }
};
