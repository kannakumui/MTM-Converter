import { $,api,state,openPanel,closePanel,alertUser,saveBlob,toast,escape as h } from './common.js';
import { preferenceNotice } from './worker-api.js';
import {logs,feedbackUpdate} from './learning/library.js';
import { corpusRows,openCorpus } from './corpus.js';

const titles={words:'工业词汇',grammar:'工序语法',sos:'SOS 语料',cases:'生产案例',feedback:'修正反馈',conflicts:'差异审核',versions:'版本管理'};
const categories=['词汇缺失','同义词映射错误','实体关系错误','上下文推理错误','语法模板不足','专业拆合错误','参数错误','编码规则错误'];
const short=r=>({source:r.sourceText,ids:r.input.segmentIds,standard:r.standardDescription,category:r.actionFamily,code:r.code,parameters:r.parameters,quantity:r.quantity,frequency:r.frequency,status:r.reviewLevel,roles:Object.fromEntries(['verb','object','origin','target','hand','tool'].map(k=>[k,r.input[k]])),semantics:r.industrial?.map(e=>({concept:e.actionConcept,quote:e.quote,id:e.actionId}))});
function writeLog(data){
  return feedbackUpdate(data,toast);
}
export function logCorrection(old,rows,index){
  if(!old.length && !rows.length)return;
  try{
    const from=old[Math.max(0,Math.min(index,old.length-1))],to=rows[index];
    const ids=new Set([...(from?.input.segmentIds||[]),...(to?.input.segmentIds||[])]);
    const related=(r,i)=>ids.size?r.input.segmentIds.some(k=>ids.has(k)):i===index;
    const a=old.filter(related).map(short),b=rows.filter(related).map(short);
    if(JSON.stringify(a)===JSON.stringify(b))return;
    const kind=a.length!==b.length?5:!from?.actionFamily?0:from.actionFamily!==to?.actionFamily?1:from.input.object!==to?.input.object?2:from.standardDescription!==to?.standardDescription?4:6;
    writeLog([{id:crypto.randomUUID(),time:new Date().toLocaleString(),before:a,after:b,kind:categories[kind],reason:'',status:'待复核'},...logs()]);
  }catch{toast('修正记录未保存，当前结果已重编')}
}
const btn=(action,text,i='',style='')=>`<button type="button" class="${style}" data-hub="${action}" data-i="${i}">${h(text)}</button>`;
const detail=(label,x)=>`<details><summary>${h(label)}</summary><pre>${h(JSON.stringify(x,null,2))}</pre></details>`;
const options=(arr,val)=>arr.map(k=>`<option ${k===val?'selected':''}>${h(k)}</option>`).join('');
const download=(name,d)=>saveBlob(new Blob([JSON.stringify(d,null,2)],{type:'application/json'}),name+'.json');
const clip=(v,n=75)=>String(v||'').length>n?String(v).slice(0,n)+'…':String(v||'');
const item=(name,sub,actions='',extra='')=>`<div class="hub-row"><div><b>${h(name)}</b><p>${h(sub)}</p>${extra}</div><div class="hub-actions">${actions}</div></div>`;
let knowledge,tab='words',query='',rows=[],hits=[],page=0,kind='',batch=[],cases=[],caseHits=[],work=[],active=false, cancelled=false;
const size=18;
function conceptSelect(id,value){return `<select id="${id}"><option value="">未归类</option>${Object.entries(knowledge.ontology).map(([k,v])=>`<option value="${h(k)}" ${k===value?'selected':''}>${h(v.name)}</option>`).join('')}</select>`}
const lookup=k=>knowledge.ontology[k]?.name||k;
function showDraft(word='',concept='',source='',slot='VERB',aliases='',frequency=0,editId=''){
  $('hub-edit').innerHTML=`<form id="term-form"><div class="fields">
  <label class="field">标准名称<input required id="term-name" maxlength="96" value="${h(word)}"></label>
  <label class="field">词性或槽位<select id="term-slot">${options(['VERB','OBJ','SRC','DST','TOOL','EQP','DIR','QTY','ATTR','REL','PHRASE','PROC'],slot)}</select></label>
  <label class="field">同义词（以逗号分隔）<input id="term-alias" maxlength="600" value="${h(aliases)}"></label>
  <label class="field">动作概念${conceptSelect('term-concept',concept)}</label>
  <label class="field">出处<input id="term-origin" maxlength="300" required value="${h(clip(source,275)||'人工维护')}"></label>
  <label class="field">适用语境<input id="term-context" maxlength="120" placeholder="例如仅限工件受力"></label></div>
  <p>保存后进入差异审核。仅审核启用后参与语义分析，不能直接指定 MTM 代码。</p>
  <footer class="actions">${btn('cancel','取消')}<button type="submit" class="primary">保存待审词条</button></footer></form>`;
  $('term-name').focus();
  $('term-form').onsubmit=async e=>{
    e.preventDefault();
    const d=structuredClone(knowledge.data),c=$('term-concept').value;
    if(editId) d.custom=d.custom.filter(t=>t.id!==editId);
    d.custom.push({id:editId||'usr-'+crypto.randomUUID(),name:$('term-name').value.trim(),slot:$('term-slot').value,aliases:$('term-alias').value.split(/[,，、]/).map(v=>v.trim()).filter(Boolean),concepts:c?[c]:[],frequency,status:'待确认',source:$('term-origin').value.trim(),context:$('term-context').value.trim(),enabled:false});
    await update({data:d,note:'新增待审词条'},'conflicts');
  };
}
async function update(payload,next=tab){
  if(active)return;
  active=true;
  try{
    await api('knowledge/save',payload);
    window.dispatchEvent(new Event('knowledge-changed'));
    const warning=preferenceNotice();
    await openHub(next);
    if(warning)alertUser(warning);else toast('已更新本机知识版本');
  }catch(e){alertUser(e)}finally{active=false}
}
const pending=(x,i)=>item(x.name,[x.slot,...(x.concepts||[]).map(lookup),...(x.aliases||[]),x.source].join(' · '),btn('approveWord','审核启用',i)+btn('editWord','修订',i),detail('查看词条',x));
function sourceList(){
  const {entries,stats,aggregate,data,versions}=knowledge;
  const code=x=>x.ids.join(',')+' '+x.kind+' '+x.form;
  const unresolved=stats.conflicts.filter(x=>!data.resolved.includes(code(x)));
  const controls=[],dataRows=[];
  function add(obj,filter,create){
    dataRows.push({obj,filter,create});
  }
  if(tab==='words'){
    controls.push(btn('new','新增词条','','primary'),btn('exportWords','导出完整词库'));
    for(const x of entries)add(x,x.slot,(x,i)=>item(x.name,[x.slot,...x.concepts.map(lookup),'频次 '+x.frequency,x.status,x.enabled?'启用':'未启用',x.source].join(' · '),btn('editWord',x.id.startsWith('usr-')?'修订':'补充同义词',i)+(x.status==='待确认'&&!x.enabled&&x.id.startsWith('usr-')?btn('approveWord','审核启用',i):btn('toggleWord',x.enabled?'停用':'启用',i)),(x.aliases.length?'<small>'+h(clip(x.aliases.join('、'),150))+'</small>':'')+detail('词义、适用条件与出处',x)));
  }else if(tab==='grammar'){
    controls.push(btn('createTemplate','新增模板','','primary'),btn('concepts','查看动作本体'));
    for(const t of [...data.templates,...aggregate.patterns.filter(t=>!data.templates.some(i=>i.pattern===t.pattern&&i.concept===t.concept))])add(t,t.status,(t,i)=>item(t.pattern,[lookup(t.concept),t.source,'出现 '+(t.frequency||0)+' 次',t.status].join(' · '),btn('template',t.enabled?'停用':t.status==='已审核'?'启用':'审核启用',i)));
  }else if(tab==='sos'){
    controls.push(btn('corpus','导入与管理','','primary'),btn('mine','提取候选知识'),btn('showRaw','查看本机原文'));
    if(batch.length){
      controls.push(btn('exportMined','导出候选'));
      for(const x of batch)add(x,x.kind,(x,i)=>item(x.value,x.kind+' · '+x.count+' 次 · '+x.source,x.kind==='句型'?btn('queueTemplate','加入待审',i):btn('draft','提议词条',i),detail('查看来源',{原文:x.sample,概念:lookup(x.concept)})));
    }else for(const x of work)add(x,'原始 SOS',x=>item(x.text,x.source, '',detail('原文、行列与手别',x)));
  }else if(tab==='cases'){
    controls.push(btn('search','相似检索','','primary'),btn('allCases','全部案例'),btn('manage','管理已审案例'));
    for(const x of (caseHits.length?caseHits:cases))add(x,x.reviewer||'人工修正',x=>item(x.standard,x.family+' · '+x.scope+' · '+x.reviewer+' · '+x.boundaries,'', (x.similar?'<small>相同特征　'+h(x.similar.join('、'))+'　差异　'+h(x.different.join('、'))+'</small>':'')+detail('审核详情',x)));
    if(!caseHits.length)for(const x of logs().filter(x=>x.status==='待复核'))add(x,'候选案例',x=>item(x.after[0]?.standard||'边界已修改','待复核 · 禁止发送给模型',btn('feedback','修正反馈')));
    if(!caseHits.length)for(const x of work)add(x,'原始 SOS',x=>item(x.text,x.source+' · 原始 SOS，仅本机查看'));
  }else if(tab==='conflicts'){
    for(const x of data.custom.filter(x=>x.status==='待确认'))add(x,'个人待审',pending);
    for(const x of unresolved)add(x,x.kind,(x,i)=>item(x.form,x.kind+' · '+x.reason+' · '+x.ids.join(' / '),btn('resolve','保留规则并记录',i)));
    for(const x of stats.gaps)add(x,'BPS6 缺口',(x,i)=>item(x.name,'BPS6 · '+x.slot+' · 频次 '+x.frequency,btn('draft','提议归一',i)));
  }else if(tab==='feedback'){
    controls.push(btn('exportLog','导出反馈'),btn('clearLog','清除记录'));
    for(const x of logs())add(x,x.status,(x,i)=>item(x.after[0]?.standard||x.before[0]?.standard||'手动调整',x.kind+' · '+x.time+' · '+x.status+' '+x.reason,btn('note','填写依据',i)+btn('draft','提取词义',i),detail('调整前后与原始证据',x)));
  }else{
    controls.push(btn('export','导出知识版本','','primary'),btn('import','导入版本'),'<input type="file" hidden id="hub-import" accept=".json">');
    versions.forEach((x,i)=>add({...x,pos:i},'本机备份',x=>item(x.note+' · '+x.revision,'与当前相比，新增 '+x.added.length+' 项，移除 '+x.removed.length+' 项，修改 '+x.modified.length+' 项',btn('restore','回滚到此版',x.pos),detail('版本差异',x))));
  }
  rows=dataRows;return controls.join('');
}
function render(){
  const {stats:{counts:c},aggregate:g,data}=knowledge;
  const controls=sourceList();
  const hist=tab==='sos'?'已处理 MOE1 '+g.documents+' 份文档、'+g.rows+' 条文本。内置匿名结构统计。本机另存 '+work.length+' 条原文。':tab==='grammar'?'审核启用后按概念检索，作为 AI 角色参考。专业拆合与工时规则独立保留。':tab==='feedback'?'修正保存在当前浏览器，不设固定条数。反馈不会自动改写编码规则。':tab==='cases'?'仅已确认的案例可在授权后发送给模型。输入动作，点击相似检索，核对角色与差异。':tab==='versions'?'仅备份词条变更、语法与差异处置，保留最近 8 次以内的版本。导入时替换本机扩展，所有词条和模板须重新审核。':tab==='conflicts'?'同一表达可以有多个解释。原词表声明的编码、精度与时间都不能覆盖工序卡。':'原文词形优先最长匹配，同形多义结合对象与工序状态核对。';
  openPanel('工业知识库',`<nav class="tabs">${Object.entries(titles).map(([k,v])=>`<button data-hub="tab" data-name="${k}" aria-pressed="${tab===k}">${v}</button>`).join('')}</nav>
  <div class="hub"><div class="hub-stats"><span><b>${c.terms+c.custom}</b> 词条</span><span><b>${c.concepts}</b> 动作概念</span><span><b>${g.patterns.length}</b> 高频句型</span><span><b>${cases.length}</b> 审核案例</span><small>本机版本 ${h(knowledge.revision)}</small></div>
  <p>${h(hist)} <a href="/validation-v191.html" target="_blank" rel="noopener">查看 MTM Converter V1.9.1 验证记录</a></p><div class="hub-actions">${controls}</div><div id="hub-edit"></div>
  <div class="hub-tools"><input id="hub-query" aria-label="搜索" placeholder="${tab==='cases'?'输入完整动作或筛选案例':'搜索名称、同义词、来源或内容'}" value="${h(query)}"><select id="hub-kind" aria-label="筛选范围"><option value="">全部分类</option>${options([...new Set(rows.map(x=>x.filter))],kind)}</select></div>
  <div id="hub-list"></div><footer id="hub-footer"></footer></div>`,'knowledge');
  $('dialog-content').onclick=e=>{const b=e.target.closest('[data-hub]');if(b)handle(b.dataset).catch(alertUser)};
  $('hub-query').oninput=e=>{query=e.target.value;page=0;filter()};
  $('hub-kind').onchange=e=>{kind=e.target.value;page=0;filter()};
  if($('hub-import'))$('hub-import').onchange=importVersion;
  filter();
}
function filter(){
  const q=query.trim().toLowerCase();
  hits=rows.filter(x=>(!kind||x.filter===kind)&&(!q||JSON.stringify(x.obj).toLowerCase().includes(q)));
  $('hub-list').innerHTML=hits.slice(page*size,page*size+size).map((x,i)=>x.create(x.obj,page*size+i)).join('')||'<div class="hub-empty">当前没有符合条件的记录</div>';
  $('hub-footer').innerHTML=`<span>共 ${hits.length} 项　${page+1} / ${Math.max(1,Math.ceil(hits.length/size))} 页</span>${page?btn('prev','上一页'):''}${(page+1)*size<hits.length?btn('next','下一页'):''}`;
}
async function importVersion(e){
  const file=e.target.files?.[0];if(!file)return;
  try{
    if(file.size>2000000)throw Error('知识版本过大');
    const x=JSON.parse(await file.text());
    if(x.schema!=='mtm-knowledge/1'||!x.data)throw Error('请选择导出的知识版本 JSON');
    if(confirm('导入后替换当前扩展库。所有导入项须重新审核，是否继续？'))await update({data:x.data,imported:true,note:'导入待审版本'});
  }catch(err){alertUser(err)}
}
async function handle({hub:action,i,name}){
  if(active && !['stop'].includes(action))return;
  const x=hits[Number(i)]?.obj;
  const d=structuredClone(knowledge.data);
  const op=(note,dest)=>update({data:d,note},dest);
  const source=x?.source||x?.after?.[0]?.source||x?.before?.[0]?.source||'人工修正';
  switch(action){
    case 'tab':return openHub(name);
    case 'cancel':$('hub-edit').innerHTML='';return;
    case 'prev':case 'next':page+=action==='next'?1:-1;filter();$('dialog-content').scrollTop=0;return;
    case 'corpus':closePanel();return openCorpus();
    case 'mine':return mineCorpus(work);
    case 'stop':cancelled=true;return;
    case 'showRaw':batch=[];return openHub('sos');
    case 'feedback':return openHub('feedback');
    case 'manage':closePanel();$('rules-status').click();$('panel').querySelector('[data-tab="cases"]')?.click();return;
    case 'allCases':return openHub('cases');
    case 'search':{
      if(!query.trim())throw Error('请先在搜索框输入动作');
      const found=await api('knowledge/search',{text:query,station:$('station').value});
      if(!found.length)throw Error('没有匹配且符合工站范围的审核案例');
      caseHits=found;query='';kind='';page=0;render();return;
    }
    case 'exportWords':return download('工业词汇与动作本体',{entries:knowledge.entries,ontology:knowledge.ontology,stats:knowledge.stats});
    case 'export':return download('MTM-知识版本-'+knowledge.revision,{schema:'mtm-knowledge/1',data:d});
    case 'import':return $('hub-import').click();
    case 'exportMined':return download('本机语料候选',batch);
    case 'exportLog':return download('本机修正记录',logs());
    case 'clearLog':if(confirm('确定清除本机的全部修正记录？')){await writeLog([]);await openHub('feedback')}return;
    case 'restore':if(confirm('将当前知识库回滚至选定版本？'))await update({back:Number(i),note:'回滚至 '+knowledge.versions[i].revision});return;
    case 'concepts':$('hub-edit').innerHTML=Object.values(knowledge.ontology).map(a=>detail(a.name+' · '+a.purpose,a)).join('');return;
    case 'resolve':d.resolved.push(x.ids.join(',')+' '+x.kind+' '+x.form);return op('已阅并沿用工序卡 · '+x.form);
    case 'new':return showDraft();
    case 'draft':return showDraft(x.name||(x.kind==='工业动词'||x.kind==='工业名词'?x.value:'')||x.after?.[0]?.roles?.verb||'',x.concept||x.after?.[0]?.semantics?.[0]?.concept||'',source,x.slot||(/名词/.test(x.kind)?'OBJ':'VERB'),'',x.count||x.frequency||0);
    case 'editWord':{
      const editId=knowledge.data.custom.find(v=>v.id===x.id)?.id;
      showDraft(x.name,x.concepts?.[0],source,x.slot,(x.aliases||[]).join('，'),x.frequency,editId);
      $('term-context').value=x.context||'';
      const original=$('term-form').onsubmit;
      $('term-form').onsubmit=e=>{
        if(!editId){
          const fresh=$('term-alias').value.split(/[,，、]/).map(a=>a.trim()).filter(a=>a&&!x.aliases.includes(a)&&a!==x.name);
          if(!fresh.length){e.preventDefault();return alertUser('请补充至少一个新同义词。')}
          $('term-alias').value=fresh.join('，');
        }
        return original(e);
      };return;
    }
    case 'toggleWord':{
      const entry=d.custom.find(v=>v.id===x.id);
      if(entry)entry.enabled=!x.enabled;
      d.disabled=d.disabled.filter(id=>id!==x.id);
      if(x.enabled)d.disabled.push(x.id);
      return op((x.enabled?'停用 ':'启用 ')+x.name);
    }
    case 'approveWord':{
      const entry=d.custom.find(v=>v.id===x.id);
      if(!entry)throw Error('请重新打开词库');
      const forms=[entry.name,...(entry.aliases||[])].map(s=>s.toLowerCase());
      const conflicts=knowledge.entries.filter(v=>v.id!==x.id&&v.enabled&&[v.name,...v.aliases].some(f=>forms.includes(f.toLowerCase())));
      if(!confirm('确认已核对该词义与适用语境？'+(conflicts.length?'已有同形词条 '+conflicts.map(v=>v.name).slice(0,6).join('、')+'。将并列保留候选。':'')))return;
      entry.status='已审核';entry.enabled=true;d.disabled=d.disabled.filter(id=>id!==entry.id);return op('审核启用 '+x.name,'words');
    }
    case 'note':{
      $('hub-edit').innerHTML=`<form id="fix-form"><label class="field">问题类型<select id="fix-type">${options(categories,x.kind)}</select></label><label class="field">修正理由<input id="fix-reason" maxlength="260" value="${h(x.reason)}" required></label><footer class="actions">${btn('cancel','取消')}<button type="submit" class="primary">记录复核依据</button></footer></form>`;
      $('fix-reason').focus();
      $('fix-form').onsubmit=async e=>{e.preventDefault();const list=logs();const record=list.find(t=>t.id===x.id);
        if(!record||!$('fix-reason').value.trim())return;
        Object.assign(record,{kind:$('fix-type').value,reason:$('fix-reason').value.trim(),status:'已记录依据'});
        await writeLog(list);openHub('feedback').catch(alertUser);};return;
    }
    case 'createTemplate':{
      $('hub-edit').innerHTML=`<form id="pat-form"><label class="field">动作概念${conceptSelect('concept','acquire')}</label><label class="field">角色顺序<input required maxlength="96" id="pattern" placeholder="来源 + 取得控制 + 对象"></label><footer class="actions">${btn('cancel','取消')}<button class="primary" type="submit">加入待审</button></footer></form>`;
      $('pattern').focus();$('pat-form').onsubmit=e=>{
        e.preventDefault();
        const concept=$('concept').value,pattern=$('pattern').value.trim();
        if(!concept||!pattern.includes('+')||!pattern.includes(lookup(concept)))return alertUser('请填写带有概念名称及角色的句型');
        d.templates.push({pattern,concept,status:'待确认',source:'人工维护',enabled:false});op('新增语法候选')
      };return;
    }
    case 'queueTemplate':case 'template':{
      const t={pattern:x.pattern||x.value,concept:x.concept,source:x.source,frequency:x.frequency||x.count||0};
      if(action==='template'&&!x.enabled&&!confirm('已核对概念与语法结构，并将其作为同类动作参考？'))return;
      t.enabled=action==='template'&&!x.enabled;t.status=action==='template'?'已审核':'待确认';
      d.templates=d.templates.filter(p=>p.pattern!==t.pattern||p.concept!==t.concept);
      d.templates.push(t);return op((t.enabled?'启用':'保存')+'句型 '+t.pattern,'grammar');
    }
  }
}
export async function openHub(next='words'){
  if(!state.config)return;
  tab=next;query=kind='';page=0;caseHits=[];
  [knowledge,cases]=await Promise.all([api('knowledge'),api('cases')]);
  let unavailable=false;
  if(tab==='cases'||tab==='sos')work=await corpusRows().catch(()=>{unavailable=true;return []});
  if(unavailable){render();return alertUser('浏览器未能读取 SOS 数据库，请检查站点存储权限。')}
  render();
}
export async function mineCorpus(list){
  if(!list.length){if($('panel').open)alertUser('请先从本机导入 SOS 文件');return}
  const aggregated=new Map();active=true;cancelled=false;
  openPanel('提取候选知识','<p id="mining">正在建立词形和角色索引…</p><progress id="mine-count" value="0" max="'+list.length+'"></progress><footer class="actions">'+btn('stop','取消提取')+'</footer>','knowledge');
  $('dialog-content').querySelector('[data-hub="stop"]').onclick=()=>{cancelled=true};
  try{
    for(let p=0;p<list.length;p+=60){
      if(cancelled||!$('mine-count')||!$('panel').open)return;
      const chunk=await api('knowledge/mine',{rows:list.slice(p,p+60)});
      for(const x of chunk){
        const k=JSON.stringify([x.kind,x.value,x.concept]);
        if(aggregated.has(k))aggregated.get(k).count+=x.count;
        else aggregated.set(k,x);
      }
      if(!$('mine-count')||!$('panel').open)return;
      const n=Math.min(p+60,list.length);
      $('mine-count').value=n;$('mining').textContent='已处理 '+n+' / '+list.length+' 条原文';
    }
    if(!cancelled)batch=[...aggregated.values()].sort((a,b)=>b.count-a.count);
  }finally{active=false;if($('mine-count')&&$('panel').open)await openHub('sos')}
}
