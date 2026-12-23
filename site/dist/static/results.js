import {displayCode, visibleCodes, judgmentFields, formula, sourceSummary} from './display.js';
import { $, state, icon, escape as h, pairs, options, weightOptions, pickOptions, placeOptions, distanceOptions, copy } from './common.js';

// The projection accepts immutable inputs. Only clone the row being changed.
export const inputs = (index=null) => state.rows.map((r,i)=>index===null || index===i ? copy(r.input) : r.input);
const stamp = row => [row.station,row.timestamp,row.hand].filter(Boolean).join(' · ');
const statusNames = ['推测候选','默认参数','规则匹配','历史纠正','已确认','待核实','人工修改','不计时'];
function output(row) {
  if(row.input.noCount) return '不计时';
  if(statusNames.includes(row.outputState)) return row.outputState;
  return row.eligible?'已确认':row.memory?'历史纠正':'待核实';
}
const toneFor = row => ({
  '已确认':'approved','历史纠正':'history','人工修改':'manual','规则匹配':'matched','不计时':'process'
})[output(row)] || 'review';
const uncertain = (r,k) => output(r)!=='已确认' && /默认|推断|推测|假设|待核实|补全/.test(r.parameterSources?.[k]||'');
const currentOf = (r,k) => r.parameters?.[k]??r.input.parameters?.[k];

function quickFactors(row,i) {
  const family=row.actionFamily, card=state.config.rules.编码.条件表;
  const controls=[];
  const add = (key,label,choices,current=currentOf(row,key)) => {
    const title=[label,current,row.parameterSources?.[key]].filter(Boolean).join(' · ');
    const column=key==='actionFamily'?'data-col="actionFamily"':'data-factor="'+key+'"';
    const missing=current==null || current==='';
    controls.push(`<label class="factor ${uncertain(row,key)?'check-value':''}" title="${h(title)}">
      <span>${h(label)} <b>${h(missing?'选择':current)}</b></span>${icon('down')}
      <select aria-label="第 ${i+1} 行${h(label)}" ${column}>${missing?'<option disabled selected value="">请选择</option>':''}${options(choices,current)}</select></label>`);
  };
  const families=Object.entries(state.config.rules.句型).filter(([key])=>key!=='PROC'||family==='PROC').map(([key,v])=>[key,key+' · '+v.名称]);
  add('actionFamily','类别',families,family);
  if(family==='A') {
    const weight=currentOf(row,'重量档');
    const bulky=currentOf(row,'难搬');
    add('重量档',bulky?'原重量':'重量',weightOptions,bulky?row.input.parameters?.重量档??weight:weight);
    if(card.some(x=>x.类别===family&&x.条件.重量档===weight&&x.条件.抓取)) add('抓取','抓取',pickOptions);
  }
  if(['A','P','H'].includes(family)) add('放置','精度',placeOptions);
  if(['B','K','Z'].includes(family)) {
    const types=[...new Set(card.filter(x=>x.类别===family).map(x=>x.条件.类型).filter(Boolean))];
    if(types.length) add('类型','类型',types);
  }
  if(['A','P','H','B','Z'].includes(family)&&currentOf(row,'类型')!=='固定或松开') add('距离档','距离',distanceOptions);
  controls.push(`<button data-edit class="link edit-more" aria-label="编辑第 ${i+1} 行对象、工具和全部参数" title="编辑对象、工具和全部参数">${icon('edit')}</button>`);
  return '<div class="factors">'+controls.join('')+'</div>';
}

let codeCatalog;
function catalog() {
  const coding=state.config.rules.编码;
  if(codeCatalog?.coding===coding) return codeCatalog;
  const codes=new Map();
  for(const code of coding.允许清单) {
    const rule=coding.条件表.find(r=>r.基础码===code.replace(/\d$/,''));
    const text=[code,rule&&state.config.rules.句型[rule.类别]?.名称,pairs(rule?.条件),rule?.需距离后缀?'距离档 '+code.slice(-1):''].filter(Boolean).join(' · ');
    codes.set(code,text);
  }
  return codeCatalog={coding,codes};
}
function choices(row) {
  const {codes}=catalog();
  return visibleCodes(row).filter(c=>codes.has(c));
}
// Defer the full list until the control is used, to keep long worksheets small.
function expandCodes(field) {
  if(!field?.matches('select[data-col="mtmCode"]')||field.dataset.loaded) return;
  const row=state.rows[Number(field.closest('tr').dataset.index)];
  if(!row) return;
  const {codes}=catalog(), preferred=choices(row);
  const group=(label,values)=>values.length?`<optgroup label="${label}">${options(values.map(v=>[v,codes.get(v)]),preferred[0])}</optgroup>`:'';
  field.innerHTML=(preferred.length?'':'<option disabled selected value="">选择代码</option>')+
    group('当前及备选代码',preferred)+group('其他合法代码',[...codes.keys()].filter(c=>!preferred.includes(c)));
  field.dataset.loaded='true';
}
function countField(row,index,key,label) {
  const missing=key==='quantity'&&row.unitOnly&&row.quantity==null;
  const value=missing?'':row[key]??row.input[key]??1;
  const walking=key==='quantity' && row.actionFamily==='K' && row.input.verb==='行走';
  const title=[walking?'行走距离（米）':label,row.parameterSources?.[label]].filter(Boolean).join(' · ');
  return `<input class="${uncertain(row,label)?'check-value':''}" data-col="${key}" type="number" step="any" min="0" inputmode="decimal" aria-label="第 ${index+1} 行${h(title)}" title="${h(title)}" value="${h(value)}" ${missing?'placeholder="待填"':''}>${walking?'<small>米</small>':''}`;
}
function referenceLabel(row){
  return row.builtin?.match==='exact'?'内置同句':row.builtin?.match==='structure'?'相似结构':'';
}
function cellsFor(row,index) {
  const source=row.sourceText||row.input.sourceText||'手动添加';
  const label=output(row),tone=toneFor(row);
  const phrase=h(row.standardDescription||source);
  const code=choices(row)[0]||'';
  const title=[label,referenceLabel(row),row.memory?['已采用历史纠正经验',row.memory.level,row.memory.reason].filter(Boolean).join(' · '):'',row.reviewReason].filter(Boolean).join(' · ');
  return [
    `<button class="sequence" aria-haspopup="dialog" aria-label="第 ${index+1} 行判定依据" title="${h(['查看判定依据',stamp(row)].filter(Boolean).join(' · '))}">${h(row.stepId||index+1)}</button>`,
    h(source),
    `<div class="phrase-field" data-value="${phrase}"><textarea rows="1" data-col="standardDescription" aria-label="第 ${index+1} 行标准动作描述" title="按回车保存，按 Esc 取消" spellcheck="false">${phrase}</textarea></div>`,
    `<label class="code-select" title="选择 MTM-UAS 代码"><span class="code ${tone==='approved'?'official':''}">${h(code||'选择')}</span>${icon('down')}<select data-col="mtmCode" aria-label="第 ${index+1} 行 MTM-UAS 代码"><option selected value="${h(code)}">${h(code)}</option></select></label>`,
    `<div class="quantity">${countField(row,index,'quantity','数量')}<span aria-hidden="true">/</span>${countField(row,index,'frequency','频率')}</div>`,
    quickFactors(row,index),
    `<button class="row-state" data-row-menu data-tone="${tone}" aria-expanded="false" aria-controls="row-menu" aria-label="第 ${index+1} 行${h(label)}，打开行操作" title="${h(title)}">${h(label)}${icon('down')}</button>`
  ];
}
export function tableRow(row,index) {
  return `<tr data-index="${index}" data-state="${h(output(row))}" aria-selected="${index===state.selected}">${cellsFor(row,index).map(cell=>'<td>'+cell+'</td>').join('')}</tr>`;
}

function showDetails(row) {
  const s=row.input, trace=row.trace||{};
  const refs=row.builtin&&row.originalEvidence?.length?row.originalEvidence:
    s.spans?.length?s.spans:row.originalEvidence?.length?row.originalEvidence:trace.events||[];
  const main=choices(row);
  const fields=[
    ['原始动作',row.sourceText||s.sourceText],['标准动作',row.standardDescription],['工站 / 手别',stamp(row)],['步骤组',row.groupId],
    ['操作内容',pairs(Object.fromEntries([['动作',s.verb],['对象',s.object],['工具',s.tool],['来源',s.origin],['目标',s.target]].filter(([,v])=>v)))],
    ['动作类别',state.config.rules.句型[row.actionFamily]?.名称],['当前状态',output(row)+(s.noCount&&s.dailyConfirmed?' · 已确认不计时':'')],
    ['内置参考',row.builtin?[referenceLabel(row),row.builtin.id,row.builtin.review].filter(Boolean).join(' · '):''],
    ['经验来源',row.memory?['已采用历史纠正经验',row.memory.level,row.memory.reason].filter(Boolean).join(' · '):''],['当前代码',main[0]],['备选代码',main.slice(1).join('、')],
    ['当前参数',pairs(row.parameters)],['次数 / 频率',[row.quantity,row.frequency].join(' / ')],
    ['参数来源',sourceSummary(row)],['工时计算',formula(row)],
    ['时值依据',row.totalTMU!=null?state.timing?.source:''],['说明',row.reviewReason],
    ...judgmentFields(row.judgment),['假设',row.assumptions?.join('、')],
    ['发生状态',row.semantics?.completion],['动作关系',trace.relation||row.semantics?.relation],['动作方向',row.semantics?.direction],
    ['并行动作',s.parallelGroup],['规则编号',row.ruleIds?.join(' / ')],['规则版本',row.ruleVersion]
  ];
  const hits=(row.bpsHits||[]).map(x=>[x.word,x.kind,x.source,x.families?.join('、'),x.start!=null?'['+x.start+', '+x.end+')':'',x.primary?'主要命中':''].filter(Boolean).join(' · '));
  const evidence=refs.map(x=>[x.line?'第 '+x.line+' 行':'',x.segmentId,x.start!=null?'['+x.start+', '+x.end+')':'',x.quote].filter(Boolean).join('　'));
  const rules=(row.ruleIds||[]).map(id=>{
    const rule=state.config.rules.拆分与例外?.find(x=>x.id===id);
    const condition=state.config.rules.编码.条件表.find(x=>id==='P1:'+x.基础码);
    if(rule) return [id,rule.处理,rule.依据].join(' · ');
    if(condition) return id+' · '+pairs(condition.条件);
  }).filter(Boolean);
  const section=(name,list)=>list.length?`<details><summary>${name} · ${list.length}</summary>${list.map(text=>'<p>'+h(text)+'</p>').join('')}</details>`:'';
  callbacks.openTrace(`<div class="trace"><dl>${fields.filter(([,v])=>v).map(([k,v])=>`<dt>${h(k)}</dt><dd>${h(v)}</dd>`).join('')}</dl>
    ${section('命中词条与来源',hits)}${section('原文定位',evidence)}${section('规则明细',rules)}</div>`);
}

function submit(list,index,kind='edit') {
  $('row-actions').open=false;
  return callbacks.recode(list,index,true,kind==='confirm',null,kind);
}
function move(index,offset) {
  const list=inputs(-1),target=index+offset;
  if(!list[target]) return;
  list.splice(target,0,list.splice(index,1)[0]);
  return submit(list,target,'move');
}
export function detail() {
  const i=state.selected;
  const r=$('result-rows').children[i]?.hidden?null:state.rows[i];
  $('detail').hidden=!r;
  $('split').disabled=$('delete').disabled=!r;
  $('merge').disabled=!r || state.rows.length<2;
  if($('rerun')) $('rerun').disabled=!r?.input.segmentIds?.length;
  if(!r) { $('detail').replaceChildren(); return; }
  const counted=output(r)!=='不计时';
  const name=state.config.rules.句型[r.actionFamily]?.名称;
  const from=r.input.manualFields?.length?'人工修改':r.memory?'历史纠正':referenceLabel(r);
  $('detail').innerHTML=`<div class="detail-head">
    <span class="step">第 ${h(r.stepId||i+1)} 步 · ${h(name||displayCode(r))}${from?' · '+h(from):''}</span>
    ${output(r)!=='已确认'&&!r.input.dailyConfirmed?'<button id="approve" class="link">'+icon('audit')+(counted?'确认本行':'确认不计时')+'</button>':''}
    <button id="full-trace" class="link">${icon('info')}详细依据</button>
    <button id="edit" class="link">${icon('edit')}编辑动作与参数</button>
    <button id="toggle-count">${icon('convert')}${counted?'改为不独立计时':'恢复独立计时'}</button>
    <div class="shift-row"><button id="move-earlier" ${!i?'disabled':''}>${icon('left')}上移</button><button id="move-later" ${i===state.rows.length-1?'disabled':''}>${icon('right')}下移</button></div>
  </div>`;
  $('full-trace').onclick=()=>showDetails(r);
  if($('approve')) $('approve').onclick=()=>submit(inputs(i),i,'confirm');
  $('edit').onclick=()=>callbacks.edit(i);
  $('move-earlier').onclick=()=>move(i,-1);
  $('move-later').onclick=()=>move(i,1);
  $('toggle-count').onclick=()=>{
    const list=inputs(i),action=list[i];
    action.noCount=counted;
    action.confirmation='';
    mark(action,'noCount');
    submit(list,i);
  };
}


let callbacks, records=new Map(), live=false, filter='all', lastInput;

function sourceKey(row,occurrences) {
  const s=row.input;
  const base=JSON.stringify(s.segmentIds?.length ? [s.segmentIds,s.spans?.map(e=>[e.start,e.end]),s.repeatRole] :
    ['manual',row.station,row.groupId,s.sourceText]);
  const ordinal=occurrences.get(base)||0;
  occurrences.set(base,ordinal+1);
  return base+'#'+ordinal;
}

// Limit DOM updates to changed cells and keep the selection stable across edits.
function patchRow(record,row,i) {
  if(!record) record={node:document.createElement('tr'),cells:[]};
  const {node}=record,rules=state.config.rules;
  if(record.row===row && record.rules===rules && record.i===i && node.dirtyCell==null) return record;
  const signature=JSON.stringify([i,row.stepId,stamp(row),row.sourceText,row.input.sourceText,row.standardDescription,
    visibleCodes(row),row.actionFamily,row.input.verb,row.quantity,row.frequency,row.parameters,row.input.parameters,
    row.parameterSources,output(row),!!row.memory,row.builtin?.match,row.reviewReason]);
  if(record.signature!==signature || record.rules!==rules || node.dirtyCell!=null) {
    const cells=cellsFor(row,i);
    cells.forEach((html,n)=>{
      if(record.cells[n]!==html || node.dirtyCell===n) (node.cells[n]||node.insertCell()).innerHTML=html;
    });
    delete node.dirtyCell;
    record.cells=cells;
    record.signature=signature;
    record.rules=rules;
    record.tone=toneFor(row);
    node.dataset.index=String(i);
    node.dataset.state=output(row);
    if(output(row)==='已确认') node.dataset.confirmed='true';
    else delete node.dataset.confirmed;
    const field=node.querySelector('[data-col=mtmCode]');
    if(field && field.dataset.loaded) delete field.dataset.loaded;
  }
  record.row=row;
  record.i=i;
  return record;
}
function syncFilter() {
  let shown=0, nearest=-1, review=0, approved=0;
  for(const {node,tone,i} of records.values()) {
    if(tone==='review') review++;
    if(tone==='approved') approved++;
    const hide=filter!=='all' && tone!==filter;
    if(node.hidden!==hide) node.hidden=hide;
    if(!hide) {
      if(nearest<0 || Math.abs(i-state.selected)<Math.abs(nearest-state.selected)) nearest=i;
      shown++;
    }
  }
  if(!live && nearest>=0 && $('result-rows').children[state.selected]?.hidden) state.selected=nearest;
  for(const {node,i} of records.values()) {
    const selected=String(!live && !node.hidden && i===state.selected);
    if(node.getAttribute('aria-selected')!==selected) node.setAttribute('aria-selected',selected);
  }
  for(const b of $('filters').querySelectorAll('[data-filter]')) {
    const active=String(b.dataset.filter===filter);
    if(b.getAttribute('aria-pressed')!==active) b.setAttribute('aria-pressed',active);
  }
  const count=(filter==='all'?'':shown+' / ')+records.size+' 条';
  if($('row-count').textContent!==count) $('row-count').textContent=count;
  for(const [id,value] of [['review-total',review],['approved-total',approved]]) {
    const text=records.size?String(value):'';
    if($(id) && $(id).textContent!==text) $(id).textContent=text;
  }
  $('empty').hidden=shown>0;
  $('empty-reset').hidden=!!shown || filter==='all';
  $('empty-source').hidden=live||!!shown||filter!=='all'||!state.sourceMap;
  $('go-input').hidden=filter!=='all';
  if(!shown) $('empty').querySelector('strong').textContent=filter!=='all'?'当前没有'+(filter==='review'?'待核对':'已确认')+'的动作':
    live?'正在生成候选代码…':state.excluded?.length?'原文与不计时依据已保留':'暂无转换结果';
}
function changeFilter(value) {
  if(filter===value) return;
  filter=value;
  syncFilter();
  if(!live) detail();
  $('table-wrap').scrollTop=0;
}
function syncRows(rows) {
  const body=$('result-rows'), wrap=$('table-wrap');
  const next=new Map(), occurrences=new Map();
  let anchor,top;
  if(wrap.scrollTop>0) {
    const bounds=wrap.getBoundingClientRect();
    anchor=document.elementFromPoint(bounds.left+12,bounds.top+body.closest('table').tHead.offsetHeight+3)?.closest('#result-rows tr');
    top=anchor?.getBoundingClientRect().top;
  }
  rows.forEach((row,i)=>{
    const key=sourceKey(row,occurrences);
    next.set(key,patchRow(records.get(key),row,i));
  });
  for(const [key,{node}] of records) if(!next.has(key)) node.remove();
  let cursor=body.firstElementChild;
  const tail=document.createDocumentFragment();
  for(const {node} of next.values()) {
    if(!cursor) tail.append(node);
    else if(node===cursor) cursor=cursor.nextElementSibling;
    else body.insertBefore(node,cursor);
  }
  if(tail.childElementCount) body.append(tail);
  records=next;
  if(!rows.length) filter='all';
  syncFilter();
  if(anchor?.isConnected && !anchor.hidden) {
    const delta=anchor.getBoundingClientRect().top-top;
    if(Math.abs(delta)>0.5) wrap.scrollTop+=delta;
  }
}
export function renderLiveRows(rows) {
  if(!live) filter='all';
  live=true;
  $('table-controls').disabled=true;
  $('row-actions').open=false;
  $('review-bar').hidden=$('detail').hidden=true;
  $('export').disabled=document.querySelector('[data-export=csv]').disabled=!rows.length;
  syncRows(rows);
}
export function renderRows() {
  const {rows}=state;
  if(!live && lastInput!==state.lastInput) filter='all';
  lastInput=state.lastInput;
  live=false;
  $('table-controls').disabled=state.busy;
  state.selected=Math.max(0,Math.min(state.selected,rows.length-1));
  syncRows(rows);
  const t=state.timing, times=$('daily-time');
  times.hidden=!rows.length||!t;
  if(!times.hidden){
    const seconds=n=>Number(n||0).toLocaleString('zh-CN',{maximumFractionDigits:3})+' 秒';
    const adopted=rows.filter(r=>r.memory).length;
    times.textContent=['已确认 '+seconds(t.confirmedSeconds),'预估（含已确认） '+seconds(t.estimatedSeconds),
      t.omittedCount?t.omittedCount+' 行不计时':'',adopted?'采用历史纠正 '+adopted+' 行':''].filter(Boolean).join('　·　');
  }
  const skipped=state.excluded||[];
  const counts=new Map();
  for(const r of rows) counts.set(output(r),(counts.get(output(r))||0)+1);
  $('review-bar').hidden=!(skipped.length || rows.length);
  const linked=rows.filter(r=>r.builtin&&!r.memory&&!r.input.manualFields?.length);
  const exact=linked.filter(r=>r.builtin.match==='exact').length;
  $('review-count').textContent=[exact?'内置同句 '+exact+' 行':'',linked.length>exact?'相似结构 '+(linked.length-exact)+' 行':'',
    ...[...counts].map(([name,n])=>n+' 条'+name)].filter(Boolean).join('　');
  $('show-excluded').hidden=!skipped.length;
  $('show-excluded').textContent='不计时依据 '+skipped.length+' 条 ›';
  $('show-excluded').onclick=()=>callbacks.openTrace(`<div class="trace"><h3>不独立计码的原文与依据</h3>
    ${skipped.map(e=>`<p><b>${h(e.completion)}</b><br>${h(e.originalEvidence?.map(x=>x.quote).join(' ／ ')||e.quote||e.sourceText)}<br>${h(e.ruleIds?.join(' / '))}　${h(e.reason)}</p>`).join('')}</div>`);
  $('export').disabled=$('recode').disabled=!rows.length && !skipped.length;
  document.querySelector('[data-export=csv]').disabled=!rows.length;
  detail();
}
export function selectRow(index) {
  if(index===state.selected || !state.rows[index]) return;
  $('result-rows').querySelector('tr[aria-selected=true]')?.setAttribute('aria-selected','false');
  state.selected=index;
  $('result-rows').children[index].setAttribute('aria-selected','true');
  detail();
}

export function mark(action,key,keep=true) {
  action.dailyConfirmed=false;
  action.historyFields=(action.historyFields||[]).filter(k=>k!==key);
  action.linkedFields=(action.linkedFields||[]).filter(k=>k!==key);
  const fields=new Set(action.manualFields||[]);
  if(keep) fields.add(key);
  else fields.delete(key);
  action.manualFields=[...fields];
}
export function releaseCode(action) {
  delete action.mtmCode;
  action.choice='';
  mark(action,'mtmCode',false);
}
export function setCategory(action, value) {
  if(action.actionFamily===value) return;
  releaseCode(action);
  action.actionFamily=value;
  const allowed=state.config.rules.执行策略?.参数字段?.[value]||[];
  if(value) action.guessed=false;
  for(const key of Object.keys(action.parameters||{})) {
    if(key==='类型'||!allowed.includes(key)) {
      delete action.parameters[key];
      mark(action,key,false);
    }
  }
  action.ruleHints=[];
  action.heldConfirmed=false;
  mark(action,'actionFamily',!!value);
}

function commit(field) {
  const key=field.dataset.col,k=field.dataset.factor;
  if(!key && !k) return;
  const tr=field.closest('tr'),i=Number(tr.dataset.index),row=state.rows[i];
  if(!row) return;
  const list=inputs(i),action=list[i];
  if(k) {
    if(!field.value || field.value===String(k==='重量档'&&currentOf(row,'难搬')?
      row.input.parameters?.重量档??currentOf(row,k):currentOf(row,k))) return;
    releaseCode(action);
    action.parameters={...action.parameters,[k]:k==='距离档'?Number(field.value):field.value};
    mark(action,k);
    const reset=k==='重量档'?['重量kg']:k==='距离档'?['距离cm']:
      k==='类型'&&field.value==='固定或松开'?['距离档','距离cm']:[];
    for(const old of reset) { delete action.parameters[old]; mark(action,old,false); }
  } else if(key==='mtmCode') {
    if(!catalog().codes.has(field.value)||field.value===choices(row)[0]) return;
    action.mtmCode=field.value;
    action.choice='';
    mark(action,key);
  } else if(key==='actionFamily') {
    if(row.actionFamily===field.value) return;
    setCategory(action,field.value);
  } else if(key==='standardDescription') {
    const value=field.value.trim();
    if(!value||value===field.defaultValue.trim()) {
      field.value=field.defaultValue;
      field.parentNode.dataset.value=field.value;
      return;
    }
    action.standardDescription=value;
    action.reparse=true;
    mark(action,key);
  } else {
    if(!field.checkValidity()||!(field.valueAsNumber>0)) {
      field.value=field.defaultValue;
      callbacks.error('数量和频率应大于零。');
      return;
    }
    if(field.valueAsNumber===Number(field.defaultValue)) {
      field.value=field.defaultValue;
      return;
    }
    action[key]=field.valueAsNumber;
    mark(action,key);
  }
  action.confirmation='';
  tr.dirtyCell=field.closest('td').cellIndex;
  const active=document.activeElement===field;
  Promise.resolve(submit(list,i)).then(()=>{
    if(active && document.activeElement===document.body && tableVisible(i)) {
      const selector=k?'[data-factor="'+k+'"]':'[data-col="'+key+'"]';
      $('result-rows').children[i]?.querySelector(selector)?.focus({preventScroll:true});
    }
  }).catch(callbacks.error);
}
const tableVisible=i=>state.selected===i&&!$('result-rows').children[i]?.hidden;
export function wireResults(actions) {
  callbacks=actions;
  const table=$('result-rows');
  $('filters').onclick=event=>{
    const button=event.target.closest('[data-filter]');
    if(button) changeFilter(button.dataset.filter);
  };
  $('empty-reset').onclick=()=>{
    changeFilter('all');
    $('filters').querySelector('[data-filter=all]').focus();
  };
  if(!CSS.supports('field-sizing','content')) table.addEventListener('input',event=>{
    if(event.target.matches('textarea')) event.target.parentNode.dataset.value=event.target.value;
  });
  table.addEventListener('focusin',event=>{
    if(live||state.busy) return;
    selectRow(Number(event.target.closest('tr').dataset.index));
    expandCodes(event.target);
  });
  table.addEventListener('pointerdown',event=>{if(!live&&!state.busy) expandCodes(event.target);});
  table.addEventListener('click',event=>{
    const tr=event.target.closest('tr');
    if(!tr || live || state.busy) return;
    const index=Number(tr.dataset.index);
    selectRow(index);
    if(event.target.closest('[data-edit]')) actions.edit(index);
    if(event.target.closest('.sequence')) $('full-trace').click();
  });
  table.addEventListener('keydown',event=>{
    if(live||state.busy||event.isComposing||!event.target.matches('textarea,input')) return;
    if(event.key==='Escape') {
      event.preventDefault();
      event.target.value=event.target.defaultValue;
      if(event.target.matches('textarea')) event.target.parentNode.dataset.value=event.target.value;
      event.target.blur();
    } else if(event.key==='Enter' && !event.shiftKey) {
      event.preventDefault();
      event.target.blur();
    }
  });
  table.addEventListener('change',event=>{if(!live&&!state.busy) commit(event.target);});
}

