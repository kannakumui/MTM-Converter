import {escape as h, icon, saveBlob, alertUser} from './common.js';

// The entire corpus stays separate from preferences, confirmed cases and model requests.
function database() {
  return new Promise((resolve,reject)=>{
    const request=indexedDB.open('mtm-sos-evidence',1);
    request.onupgradeneeded=()=>{
      request.result.createObjectStore('documents',{keyPath:'id'});
      request.result.createObjectStore('history');
    };
    request.onsuccess=()=>resolve(request.result);
    request.onerror=()=>reject(request.error);
    request.onblocked=()=>reject(new Error('请关闭其他打开语料库的标签页后再试'));
  });
}
async function operation(name,access,fn) {
  const db=await database();
  try {
    return await new Promise((resolve,reject)=>{
      const tx=db.transaction(name,access);
      const request=fn(tx.objectStore(name));
      tx.oncomplete=()=>resolve(request.result);
      tx.onabort=()=>reject(tx.error || new Error('本地存储操作中断'));
    });
  } finally { db.close(); }
}

const documents=()=>operation('documents','readonly',store=>store.getAll());
export async function corpusRows() {
  return (await documents()).flatMap(d=>d.rows);
}

const download=(name,data)=>saveBlob(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}),name);
const chunkSize=40;
const clean=values=>values.filter(Boolean).map(h).join(' · ');
const format=(...texts)=>texts.map(text=>'<td>'+text+'</td>').join('');
const table=(labels,rows)=>'<table><thead><tr>'+labels.map(x=>'<th scope="col">'+h(x)+'</th>').join('')+
  '</tr></thead><tbody>'+rows.map(x=>'<tr>'+x+'</tr>').join('')+'</tbody></table>';
const notes=record=>record.notes?.length?'<details><summary>'+h(record.notes[0])+'</summary>'+
    '<div>'+record.notes.map(h).join('<br>')+'</div></details>':'';
const meta=record=>clean([record.name,record.id?.slice(0,10)]);
const checkDoc=record=>'<input type="checkbox" data-doc="'+record.id+'" aria-label="选择 '+h(record.name)+'">';

export async function openCorpus() {
  if (document.getElementById('sos-center')) return;
  const dialog=document.createElement('dialog');
  dialog.id='sos-center';
  dialog.setAttribute('aria-labelledby','sos-title');
  dialog.innerHTML=`
    <div class="sos-titlebar">
      <h2 id="sos-title">${icon('book')}SOS 批量导入</h2>
      <button type="button" data-id="close" aria-label="关闭">${icon('close')}</button>
    </div>
    <div class="sos-body">
      <p class="sos-muted">只在本机浏览器解析和保存操作文字。未审核语料不会直接进入计码规则或发送给模型。</p>
      <div class="sos-tools">
        <button data-id="choose" class="primary">${icon('attach')}选择文件</button>
        <button data-id="folder" class="sos-secondary">${icon('plus')}选择文件夹</button>
        <input data-id="files" type="file" multiple accept=".docx,.doc,.xlsx,.txt,.json,.zip" hidden>
        <input data-id="directory" type="file" webkitdirectory multiple hidden>
        <span class="sos-muted">DOCX、XLSX、TXT、JSON、ZIP</span>
        <details class="sos-help">
          <summary>旧版 DOC 和图片</summary>
          <p>原文件请保留。用 Word 另存为 DOCX，或安装 LibreOffice，在资料目录内批量转换到独立空目录。转换后请先核对手别与表格，再选择新目录导入。</p>
          <p>Windows PowerShell</p>
          <pre>New-Item -ItemType Directory -Path .\\converted -ErrorAction Stop
$office = Join-Path $env:ProgramFiles 'LibreOffice\\program\\soffice.com'
Get-ChildItem -File -Filter *.doc | Where-Object Extension -eq '.doc' | ForEach-Object {
  &amp; $office --headless --norestore --convert-to docx --outdir .\\converted $_.FullName
  if (!(Test-Path -LiteralPath (Join-Path .\\converted ($_.BaseName + '.docx')))) { Write-Warning $_.Name }
}</pre>
          <p>图片、文本框与扫描件不做 OCR，公式、宏和外部链接不执行。含未读内容的文档会在报告中标出。</p>
        </details>
      </div>
      <div data-id="active" class="sos-progress" hidden>
        <progress data-id="progress"></progress>
        <button data-id="pause">暂停</button><button data-id="cancel">取消导入</button>
      </div>
      <div class="sos-message" data-id="message" role="status">正在读取本地索引…</div>
      <div class="sos-tabs">
        <button data-id="library">文档</button>
        <button data-id="evidence">操作文字</button>
        <button data-id="report">本批报告</button>
        <input type="search" data-id="query" autocomplete="off" aria-label="筛选文件或动作" placeholder="筛选文件或动作">
      </div>
      <div class="sos-list" data-id="list"></div>
      <div class="sos-pages">
        <span class="sos-muted" data-id="counter"></span>
        <button data-id="prev" aria-label="上一页">${icon('left')}</button>
        <button data-id="next" aria-label="下一页">${icon('right')}</button>
      </div>
    </div>
    <div class="sos-bottom">
      <button data-id="remove" class="sos-delete">${icon('delete')}移除所选</button>
      <button data-id="reportExport">${icon('import')}导出报告</button>
      <button data-id="save" class="sos-secondary">${icon('import')}导出语料</button>
      <button data-id="mine" class="primary">${icon('audit')}提取候选知识</button>
    </div>`;
  document.body.append(dialog);
  const el=name=>dialog.querySelector('[data-id="'+name+'"]');
  let docs=[], logs=[], active=null, paused=false, delayAck=false, ready=false, total=0, archiveIndex=0, writing=false, cancelRequested=false;
  let tab='library', page=0;
  const checked=new Set();
  const selected=()=>checked.size?docs.filter(doc=>checked.has(doc.id)):docs;
  const message=(value,error=false)=>{
    el('message').textContent=value;
    el('message').classList.toggle('sos-error',error);
  };
  const fail=error=>message('无法保存或读取浏览器本地数据，请检查存储权限和剩余空间。'+(error?.message || ''),true);
  function controls() {
    const busy=!!active;
    for(const key of ['choose','folder']) el(key).disabled=!ready||busy;
    el('active').hidden=!busy;
    el('remove').disabled=busy||!checked.size;
    el('remove').innerHTML=icon('delete')+'移除所选'+(checked.size?'（'+checked.size+'）':'');
    el('mine').disabled=el('save').disabled=busy||!docs.length;
    el('reportExport').disabled=busy||!logs.length;
    const target=checked.size?'所选 '+checked.size+' 份':'全部 '+docs.length+' 份';
    el('mine').title=el('save').title='范围为'+target;
  }
  function paint() {
    const q=el('query').value.trim().toLowerCase();
    const matches=(...values)=>!q||values.some(v=>String(v||'').toLowerCase().includes(q));
    let data, columns, view;
    if(tab==='library') {
      columns=['选择','文件与指纹','状态','文字条数','待核对内容'];
      data=docs.filter(d=>matches(d.name,d.id)||q&&d.rows.some(r=>matches(r.text)));
      view=d=>format(checkDoc(d),'<button class="sos-doc" data-show="'+d.id+'">'+meta(d)+'</button>',h(d.status),d.rows.length,notes(d));
    } else if(tab==='report') {
      columns=['文件','结果','新增条数','说明'];
      data=logs.filter(d=>matches(d.name,d.status,...d.notes));
      view=d=>format(meta(d),h(d.status),d.count,notes(d));
    } else {
      columns=['来源和位置','步骤','手别','操作文字','频率及分支'];
      data=selected().flatMap(d=>d.rows).filter(r=>matches(r.source,r.text,r.station,r.parallelText,r.hand));
      view=r=>format(h(r.source),h(r.step)||'—',h(r.hand)||(r.columnRole==='左右合列'?'合并列，手别未明':'—'),
        '<details><summary>'+h(r.text)+'</summary><div>原始单元格<br>'+h(r.raw)+'</div></details>',
        clean([r.frequencyConflict?'频率数值冲突，请核实':'',r.frequency,r.periodic&&!r.frequency?'周期性工作':'',r.condition,r.repetition])||'—');
    }
    for (const t of ['library','report','evidence']) el(t).setAttribute('aria-pressed',String(tab===t));
    const pages=Math.max(1,Math.ceil(data.length/chunkSize));
    page=Math.max(0,Math.min(pages-1,page));
    el('prev').disabled=!page;
    el('next').disabled=page+1>=pages;
    el('counter').textContent='共 '+data.length+' 项 · 第 '+(page+1)+' / '+pages+' 页 · 导出和提取范围为'+(checked.size?'所选 '+checked.size+' 份':'全部文档');
    el('list').innerHTML=data.length?table(columns,data.slice(page*chunkSize,(page+1)*chunkSize).map(view)):
       '<div class="sos-empty">'+icon('text')+(q?'没有符合条件的记录':tab==='report'?'尚无导入记录':'选择作业指导书或文件夹，导入后可核对每条文字的来源。')+'</div>';
    for(const input of dialog.querySelectorAll('[data-doc]')) input.checked=checked.has(input.dataset.doc);
    controls();
  }
  function switchTo(key) {
    page=0;
    tab=key;
    el('query').value='';
    paint();
    el('list').scrollTop=0;
  }
  function summary(prefix='') {
    const ignored=logs.filter(x=>x.status==='未解析').length;
    const duplicates=logs.filter(x=>x.status==='重复').length;
    const warnings=logs.filter(x=>x.status==='部分提取').length;
    message(prefix+'本地 '+docs.length+' 份文档，'+docs.reduce((a,d)=>a+d.rows.length,0)+' 条文字'+
        (logs.length?'。最近批次部分提取 '+warnings+' 份，重复 '+duplicates+' 份，未解析 '+ignored+' 份。':'。'));
  }
  function finish(prefix,problem) {
    active?.terminate();
    active=null;
    paused=delayAck=cancelRequested=false;
    summary(prefix);
    if(problem) message(problem,true);
    switchTo('report');
    operation('history','readwrite',store=>store.put(logs,'last')).catch(fail);
  }
  function showProgress(name='',fraction=0) {
    el('progress').value=Math.max(el('progress').value,archiveIndex+fraction);
    message((paused?'已请求暂停，将在当前文档后停止。':'正在解析。')+
      '输入 '+(archiveIndex+1)+' / '+total+'，已处理 '+logs.length+' 份。'+name);
  }
  async function start(files) {
    if (!files.length || active || !ready) return;
    logs=[];
    checked.clear();
    el('pause').textContent='暂停';
    el('progress').max=total=files.length;
    el('progress').value=archiveIndex=0;
    message('正在载入本地解析模块…');
    let worker;
    try {
      worker=new Worker(new URL('./corpus.worker.js',import.meta.url));
      active=worker;
      switchTo('report');
      worker.onerror=event=>{
        if(active===worker) finish('',event.message || '无法启动本地文档解析模块');
      };
      worker.onmessage=async({data})=>{
        if (worker!==active) return;
        if(data.type==='done') return finish('导入结束。');
        if(data.type==='error') return finish('','导入中断。'+data.message);
        archiveIndex=data.index;
        if(data.type==='progress') return showProgress(data.name);
        const record=data.record;
        const fraction=record.progressFraction||0;
        delete record.progressFraction;
        const log={name:record.name,id:record.id,status:record.status,notes:record.notes,count:record.rows.length};
        if(record.rows.length) {
          writing=true;
          try {
            await operation('documents','readwrite',store=>store.add(record));
            docs.push(record);
          } catch (error) {
            log.status=error.name==='ConstraintError'?'重复':'未解析';
            log.count=0;
            log.notes=[error.name==='ConstraintError'?'内容已存在':'本地写入失败。'+error.message];
          } finally { writing=false; }
        }
        if(worker!==active) return;
        logs.unshift(log);
        if(cancelRequested) return finish('已取消。已保存的文档保留。');
        showProgress(log.name,fraction);
        if(logs.length<12 || !(logs.length%10)) paint();
        if(paused) delayAck=true;
        else worker.postMessage({type:'next'});
      };
      worker.postMessage({type:'start',files,hashes:docs.map(d=>d.id)});
    } catch (error) { finish('',error.message); }
  }
  for (const key of ['library','evidence','report']) el(key).onclick=()=>switchTo(key);
  for (const [button,input] of [['choose','files'],['folder','directory']]) {
    el(button).onclick=()=>el(input).click();
    el(input).onchange=()=>{ start([...el(input).files]); el(input).value=''; };
  }
  el('pause').onclick=()=>{
    paused=!paused;
    el('pause').textContent=paused?'继续':'暂停';
    if(!paused&&delayAck){delayAck=false;active.postMessage({type:'next'});}
    showProgress();
  };
  el('cancel').onclick=()=>{
    if(writing) {cancelRequested=true;message('正在完成最后一次保存…');}
    else finish('已取消。已保存的文档保留。');
  };
  el('query').oninput=()=>{page=0;paint();};
  el('prev').onclick=()=>{page--;paint();el('list').scrollTop=0;};
  el('next').onclick=()=>{page++;paint();el('list').scrollTop=0;};
  el('list').onchange=({target})=>{
    const id=target.dataset.doc;
    if(!id) return;
    target.checked?checked.add(id):checked.delete(id);
    const y=el('list').scrollTop;
    paint();
    el('list').scrollTop=y;
  };
  el('list').onclick=({target})=>{
    const id=target.closest('[data-show]')?.dataset.show;
    if(id){checked.clear();checked.add(id);switchTo('evidence');}
  };
  el('remove').onclick=async()=>{
    if(!checked.size||!confirm('确认从本地语料库移除所选 '+checked.size+' 份文档？已生成的候选知识请到知识库单独管理。'))return;
    try {
      const ids=new Set(checked);
      await operation('documents','readwrite',store=>{let request; for(const id of ids) request=store.delete(id);return request;});
      docs=docs.filter(d=>!ids.has(d.id));
      checked.clear();
      logs=[];
      await operation('history','readwrite',store=>store.delete('last'));
      summary('已移除。');
      switchTo('library');
    } catch(error) { fail(error); }
  };
  el('mine').onclick=async()=>{
    const rows=selected().flatMap(d=>d.rows);
    try {
      const hub=await import('./hub.js');
      dialog.close();
      await hub.mineCorpus(rows);
    } catch(error) {
      if(dialog.open)message(error.message,true);
      else alertUser(error);
    }
  };
  el('save').onclick=()=>download('SOS-操作语料.json',selected().flatMap(d=>d.rows));
  el('reportExport').onclick=()=>download('SOS-导入报告.json',logs);
  dialog.oncancel=event=>{
    if(active){event.preventDefault();message('请先取消导入，或等待导入完成。');}
  };
  el('close').onclick=()=>active?message('请先取消导入，或等待导入完成。'):dialog.close();
  dialog.onclose=()=>{active?.terminate();dialog.remove();};
  controls();
  dialog.showModal();
  try {
    [docs,logs]=await Promise.all([documents(),operation('history','readonly',store=>store.get('last'))]);
    logs=logs||[];
    ready=true;
    summary();
    paint();
  } catch (error) {fail(error);}
}
