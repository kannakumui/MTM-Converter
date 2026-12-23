import {api,escape as h,toast} from '../common.js';
import {snapshot,runSync,localChoices} from './replica.js';
import {payloadJSON} from './remote.js';

let running,scheduled,initialized,mounted,serial=0;
const onChange=()=>window.dispatchEvent(new Event('knowledge-changed'));
const apply=body=>api('learning/sharedApply',body);
const stateLabel={active:'已同步',disabled:'已停用',deleted:'已删除'};
const button=(op,label,attr='')=>'<button type="button" class="lc-line" data-sync="'+op+'" '+attr+'>'+label+'</button>';
const note=r=>r.conflict?'有冲突':r.error?'本机未应用':r.pending?'等待同步':r.toApply?'本机待核验':stateLabel[r.head?.state];
const summary=p=>p?.answer?.expectedUnits?.map(u=>u.codes.join(' / ')||u.status||'未计码').join('，')||'';
const evidence=p=>p?'<details><summary>查看题目与审核答案</summary><pre tabindex="0">'+
  h(JSON.stringify({question:p.question,answer:p.answer},null,2))+'</pre></details>':'';
const date=t=>t?new Date(t).toLocaleString('zh-CN',{hour12:false}):'尚未同步';
const announce=()=>{if(mounted?.element.isConnected)render(mounted).catch(showError)};
const showError=e=>{
  const error=document.getElementById('sync-error');
  if(error)error.textContent=e.message;
};
function resetRetry(){clearTimeout(scheduled);scheduled=undefined}
async function exchange(cmd={},retry=true){
  if(cmd.type==='disable')running?.abort();
  if(!cmd.type&&running)return;
  const job=new AbortController();
  running=job;
  resetRetry();
  try{
    return await runSync(cmd,{signal:job.signal,apply,onChange});
  }catch(error){
    // One delayed retry per start/online/manual action, never a polling loop.
    if(retry&&error.retryable)scheduled=setTimeout(()=>exchange({},false).catch(showError),15000);
    if(error.name!=='AbortError')throw error;
  }finally{
    if(running===job)running=null;
  }
}
async function automatic(){
  if(!(await snapshot()).config.enabled)return;
  try{await exchange()}
  catch(error){if(!error.retryable)toast('个人同步未完成，请在学习中心查看。')}
  finally{announce()}
}
export function startSharing(){
  if(initialized)return;
  initialized=true;
  addEventListener('online',()=>automatic().catch(showError));
  automatic().catch(showError);
}
export async function sourceChanged(change){
  const {config}=await snapshot();
  if(!config.enabled)return;
  // Persist revocations even offline. They contain no source text.
  await runSync({type:'changed',...change},{localOnly:true});
  automatic().catch(showError);
}

function line(r,i){
  const p=r.head?.payload??r.pending?.payload;
  let tools='';
  const choice=(op,label)=>button(op,label,'data-row="'+i+'"');
  if(r.conflict){
    tools='<div class="lc-pair"><div>本机 · '+h(summary(r.pending.payload)||stateLabel[r.pending.state])+
      evidence(r.pending.payload)+'</div><div>云端 · '+h(summary(r.head.payload)||stateLabel[r.head.state])+
      evidence(r.head.payload)+'</div></div><div class="lc-tools">'+choice('mine','保留本机')+choice('theirs','采用云端')+'</div>';
  }else if((r.pending||r.head)&&(r.pending||r.head).state!=='deleted'){
    tools='<div class="lc-tools">'+((r.pending||r.head)?.state==='active'?choice('disableItem','停用'):'')+
      choice('delete','删除共享记录')+'</div>';
  }
  return '<li><div class="lc-heading"><strong>'+h(p?.question.sourceText||'记录 '+r.id.slice(0,8))+
    '</strong><span>'+h(note(r))+' · v'+h(r.head?.version||0)+'</span></div>'+
    (r.error||r.note?'<p class="lc-muted">'+h(r.error||r.note)+'</p>':'')+tools+'</li>';
}
async function render(ctx){
  const ticket=++serial;
  const {element:root}=ctx;
  const {config,map}=await snapshot();
  const rows=[...map.values()].sort((a,b)=>Number(b.conflict)-Number(a.conflict)||
    (b.head?.updatedAt||0)-(a.head?.updatedAt||0));
  const choices=config.enabled&&config.account?(await localChoices()).filter(c=>{
    const r=map.get(c.id);
    return !r||(!r.conflict&&!r.pending&&!r.toApply&&!r.error&&payloadJSON(c.payload)!==payloadJSON(r.head?.payload));
  }):[];
  if(ticket!==serial||!root.isConnected)return;
  const issues=rows.filter(r=>r.error||r.conflict||r.toApply||r.pending).length;
  root.innerHTML='<div class="lc-heading"><h3>个人同步</h3><div class="lc-tools">'+
    (config.enabled?button('now','立即同步')+button('disable','关闭同步'):button('enable','启用个人同步'))+'</div></div>'+
    '<p class="lc-muted">'+(config.enabled?'最近同步 · '+h(date(config.updatedAt))+'　'+rows.filter(r=>r.head?.state==='active').length+
      ' 条有效记录'+(issues?'　'+issues+' 条待处理':''):'仅保存在本机。启用后可在同一账号的其他设备上接收已授权案例。')+'</p>'+
    '<p id="sync-error" role="alert">'+h(config.error)+'</p>'+
    (choices.length?'<details><summary>选择已审核的合成题（'+choices.length+'）</summary><ul>'+
      choices.map((c,i)=>'<li><label class="check"><input type="checkbox" name="share-item" value="'+i+'">'+
        h(c.payload.question.sourceText)+' · '+h(summary(c.payload))+(map.has(c.id)?'（更新共享版本）':'')+
        '</label>'+evidence(c.payload)+'</li>').join('')+'</ul>'+button('offer','同步已选')+'</details>':'')+
    (config.enabled&&config.account&&!choices.length?'<p class="lc-muted">暂无可上传的新合成题。</p>':'')+
    (config.enabled&&rows.length?'<details '+(issues?'open':'')+'><summary>共享记录与冲突</summary><ul>'+
      rows.map(line).join('')+'</ul></details>':'');
  root.onclick=async event=>{
    const trigger=event.target.closest('[data-sync]');
    if(!trigger||root.dataset.busy==='true')return;
    const op=trigger.dataset.sync;
    const row=rows[Number(trigger.dataset.row)];
    const chosen=[...root.querySelectorAll('input[name=share-item]:checked')].map(el=>choices[Number(el.value)]);
    let cmd={};
    const confirm=ctx.confirm;
    root.dataset.busy='true';
    try{
      if(op==='enable'){
        if(!await confirm('启用个人同步？','使用当前站点登录身份，打开时自动接收已授权的非敏感合成题。上传须逐项选择。禁止上传企业资料。','启用'))return;
        cmd={type:'enable'};
      }else if(op==='disable')cmd={type:op};
      else if(op==='offer'){
        if(!chosen.length)throw Error('请先勾选要同步的合成题。');
        if(!await confirm('授权同步 '+chosen.length+' 道题？','请确认题目及审核答案均为非敏感合成数据。相同原文会更新对应版本。','确认同步'))return;
        cmd={type:'offer',choices:chosen};
      }else if(op==='mine'||op==='theirs'){
        const mine=op==='mine';
        if(!await confirm(mine?'保留本机版本？':'采用云端版本？',mine?
          '确认仅含可共享的非敏感合成数据。将以本机选择更新云端记录。':
          '将停用冲突版本的相关知识，保留本机历史。','确认'))return;
        cmd={type:'resolve',mine,id:row.id,version:row.head.version};
      }else if(op==='disableItem'||op==='delete'){
        const deleted=op==='delete';
        if(!await confirm(deleted?'删除共享记录？':'停用共享记录？','同步后各设备会停用相关知识，原始批次仍在本机保留。',deleted?'删除':'停用',true))return;
        cmd={type:'remove',deleted,id:row.id,version:row.head?.version};
      }
      trigger.disabled=true;
      trigger.textContent='处理中…';
      try{await exchange(cmd)}finally{await render(ctx)}
    }catch(e){showError(e)}
    finally{root.dataset.busy='false'}
  };
}
export function mountSharing(element,confirm){
  mounted={element,confirm};
  render(mounted).catch(e=>{element.textContent=e.message});
}
