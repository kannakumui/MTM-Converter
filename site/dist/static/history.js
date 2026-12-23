import { $, openPanel, escape as h, alertUser, state, icon } from './common.js';

// Keep source, editable inputs and their confirmation stamps. No model logs or keys.
let database;
function db(){
  return database??=new Promise((resolve,reject)=>{
    const req=indexedDB.open('mtm-converter:history',1);
    req.onupgradeneeded=()=>req.result.createObjectStore('jobs',{keyPath:'id'});
    req.onsuccess=()=>resolve(req.result);
    req.onerror=()=>reject(req.error);
  });
}
async function access(mode,operation){
  const store=(await db()).transaction('jobs',mode);
  return new Promise((resolve,reject)=>{
    const request=operation(store.objectStore('jobs'));
    store.oncomplete=()=>resolve(request?.result);
    store.onabort=()=>reject(store.error);
  });
}
// Keep provenance separate from action parameters. Older V2 worksheets have
// no sidecar and keep using their original inputs without being re-matched.
export function referenceNotes(){
  const notes={};
  state.rows.forEach((r,i)=>{
    if(!r.builtin&&!r.exactEdits?.length&&!r.memory)return;
    const {builtin,exactEdits,unitOnly,correctionAnchor,parameterSources,memory}=r;
    notes[i]={builtin,exactEdits,unitOnly,correctionAnchor,parameterSources,memory,originalEvidence:r.originalEvidence};
  });
  return notes;
}
export async function remember(id,data){
  if(!id||!data||state.example) return;
  const entry={id,dailyVersion:"2.0",referenceNotes:referenceNotes(),sourceMap:state.sourceMap,updated:Date.now(),input:data,segments:state.segments,inputs:state.rows.map(r=>r.input),
    failedIds:state.analysis?.fallback?[]:state.analysis?.diagnostics?.failedIds||[],
    version:state.version,edited:state.edited,selected:state.selected};
  try{
    await access('readwrite',store=>{
      store.put(entry);
    });
  }catch{alertUser('历史未保存，请导出结果');}
}
function historyRow(entry,index){
  const name=entry.input.station||entry.segments[0]?.station||'未命名工序';
  const when=new Date(entry.updated).toLocaleString('zh-CN',{hour12:false});
  const incomplete=entry.failedIds?.length;
  const sample=entry.segments[0]?.text||entry.input.text||'';
  return `<div class="job">
    <button data-open="${index}" type="button">
      <strong>${h(name)}</strong>
      <span class="job-sample">${h(sample.length>100?sample.slice(0,100)+'…':sample)}</span>
      <span class="job-meta"><time>${h(when)}</time><span>${h(entry.inputs.length)} 条</span>${entry.edited?'<span>已编辑</span>':''}
        ${incomplete?`<span class="job-warn">${h(incomplete)} 段未完成</span>`:''}
      </span>
      <span class="job-open">打开</span>
    </button>
    <button type="button" data-remove="${index}" aria-label="删除 ${h(name)} ${h(when)} 的历史记录">${icon('delete')}删除</button>
  </div>`;
}
export async function historyPanel(restore){
  const empty='<p class="jobs-empty">暂无历史记录。完成转换后，结果会保存在这里。</p>';
  openPanel('历史记录',`<p class="hint">保存在本机浏览器中。打开时按当前规则重算，保留手工修改。</p>
    <p role="status" id="jobs-note">正在读取记录…</p>
    <div id="jobs"></div>`,'history-view');
  const jobs=$('jobs'), note=$('jobs-note');
  const current=()=>$('panel').open&&jobs===$('jobs');
  let entries;
  try{
    entries=(await access('readonly',s=>s.getAll())).sort((a,b)=>b.updated-a.updated);
  }catch(error){
    if(current()){
      note.textContent='';
      alertUser('无法读取历史记录，请检查浏览器存储权限后重试。'+(error?.message||''));
    }
    return;
  }
  if(!current())return;
  jobs.innerHTML=entries.map(historyRow).join('')||empty;
  note.textContent='';
  jobs.onclick=async event=>{
    const button=event.target.closest('button');
    if(!button||state.busy||jobs.getAttribute('aria-busy')==='true')return;
    const open=button.dataset.open!==undefined;
    const entry=entries[Number(open?button.dataset.open:button.dataset.remove)];
    if(!open&&!confirm('删除这一条历史记录？当前工作区内容将保留。'))return;
    const row=button.closest('.job');
    const next=row.nextElementSibling||row.previousElementSibling;
    jobs.setAttribute('aria-busy','true');
    note.textContent=open?'正在按当前规则复核…':'正在删除记录…';
    $('dialog-error').hidden=true;
    try{
      if(open){
        await restore(entry);
        note.textContent='';
      }else{
        await access('readwrite',s=>s.delete(entry.id));
        if(!current())return;
        row.remove();
        if(!jobs.children.length)jobs.innerHTML=empty;
        note.textContent='已删除这条历史记录';
        (next?.querySelector('[data-open]')||$('close-dialog')).focus();
      }
    } catch(err){
      note.textContent='';
      if(current())alertUser(err);
    } finally{jobs.setAttribute('aria-busy','false')}
  };
}
