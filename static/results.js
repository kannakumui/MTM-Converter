import { $, state, icon, escape as h, pairs, families, lineStatus, copy } from './common.js';

export const inputs = () => state.rows.map(r => copy(r.input));
const stamp = row => [row.station, row.timestamp, row.hand].filter(Boolean).join(' · ');
const quantity = (row, key, title, index) => {
  const value = row.input[key];
  const num = row[key] == null ? '—' : String(Number(row[key].toFixed(6)));
  return `<input data-col="${key}" type="number" step="any" min="0" inputmode="decimal" aria-label="第 ${index+1} 行${title}" title="${title}${value == null && row[key]!=null ? '（默认值）':''}" value="${h(value)}" placeholder="${h(num)}">`;
};
function tableRow(row, index) {
  const blocked=row.audit.issues.length>0;
  const notes = (blocked?row.reviewReason:pairs(row.parameters)) || row.reviewReason || (row.actionFamily === 'PROC' ? '过程单列' : '—');
  const source = row.sourceText || row.input.sourceText || '手动添加';
  const seq = row.stepId || String(index + 1);
  return `<tr data-blocked="${blocked}" data-index="${index}" aria-selected="${index === state.selected}">
    <td><button class="sequence" aria-label="第 ${index+1} 行判定依据" title="${h(stamp(row))}">${h(seq)}</button></td>
    <td><div class="clamp" title="${h(source)}">${h(source)}</div></td>
    <td><textarea rows="2" data-col="standardDescription" aria-label="第 ${index+1} 行标准动作描述" title="编辑标准描述后按 Enter 保存" spellcheck="false">${h(row.standardDescription)}</textarea></td>
    <td><select data-col="actionFamily" aria-label="第 ${index+1} 行类别" title="${h(state.config.rules.句型[row.actionFamily]?.名称)}">${families(row.actionFamily)}</select></td>
    <td><button class="code" title="${row.eligible?'最终代码':row.code?'暂定代码，待人工核实':'查看审核依据'}" aria-label="第 ${index+1} 行代码 ${h(row.code || '未确定')}">${h(row.code || '—')}</button></td>
    <td>${quantity(row,'quantity','数量',index)}</td><td>${quantity(row,'frequency','频率',index)}</td>
    <td>${lineStatus(row)}</td>
    <td><button class="param-link" data-edit aria-label="编辑第 ${index+1} 行参数"><span class="clamp" title="${h(notes)}">${h(notes)}</span>${icon('edit')}</button></td>
  </tr>`;
}
function ruleText(row) {
  const rules=state.config.rules;
  const lines=[];
  for(const id of row.ruleIds) {
    const exception=rules.拆分与例外.find(rule => id===rule.id);
    const condition=rules.编码.条件表.find(rule => id==='P1:'+rule.基础码);
    if (exception) lines.push(id+'　'+exception.处理+'　依据 '+exception.依据);
    if (condition) lines.push(id+'　'+pairs(condition.条件)+(condition.需距离后缀?'，选用距离档 '+(row.parameters.距离档 ?? '待核实'):''));
  }
  return lines;
}

function traceHtml({events=[],vocabulary=[],relation=''}={}) {
  if(!events.length && !vocabulary.length && !relation) return '';
  const links = events.map(event=>{
    const range=event.start!=null && event.end!=null ? ' ['+event.start+', '+event.end+')' : '';
    const id=[event.id,event.segmentId].filter(Boolean).join(' · ')+range;
    const ref=event.refersTo?' → '+event.refersTo:'';
    return '<p><b>'+h(id+ref)+'</b><br>'+h(event.quote)+'</p>';
  }).join('');
  const words = vocabulary.map(v=>[v.id,v.word].join(' ')).join('、');
  return '<details open><summary>证据与关联</summary>'+
    (relation?'<p>'+h(relation)+'</p>':'')+links+
    (words?'<p><b>命中词条</b>　'+h(words)+'</p>':'')+'</details>';
}

export function detail() {
  const r = state.rows[state.selected];
  $('detail').hidden=!r;
  $('split').disabled=$('delete').disabled=!r;
  $('merge').disabled=state.rows.length<2;
  if (!r) { $('detail').replaceChildren(); return; }
  const ids = r.ruleIds.join('  /  ');
  const evidence = ruleText(r);
  const family = state.config.rules.句型[r.actionFamily];
  const question = r.reviewReason || r.input.issue;
  const assumptions = r.assumptions.join('、');
  const s = r.input;
  const sourceIds = s.segmentIds || [];
  const sourceRefs = state.segments.filter(segment => sourceIds.includes(segment.id));
  const fields = [
    ['原始描述',r.sourceText],['标准动作',r.standardDescription],['工站 / 手别', stamp(r)],['步骤组',r.groupId],
    ['审核前后',r.audit.before+' → '+r.audit.after],['最终代码',r.finalCode || (r.code?'待核实，尚未计入':'不计入')],
    ['发生状态',r.semantics.completion],['动作关系',r.semantics.relation],['动作方向',r.semantics.direction],
    ['重复操作',({first:'首次启动',following:'后续动作周期'})[s.repeatRole]],
    ['手别记录',r.trace.handSequence.join(' → ')],['缺少的参数',r.semantics.missing.join('、')],
    ['人工补录',pairs(r.semantics.manual)],['推断依据',r.semantics.inferred.map(i=>i.basis).join('、')],
    ['并行动作',s.parallelGroup],['候选代码',r.candidates.join('、')],['当前参数',pairs(r.parameters)],
    ['假设',assumptions],['核对项',question],['选码依据',ids],['规则版本',r.ruleVersion]
  ];
  const showDefaults = assumptions && r.status==='待确认-假设';
  const shortText = showDefaults ? assumptions : (question || family?.进入条件 || r.sourceText);
  $('detail').innerHTML=`<div class="detail-head">
    <h3>${icon('audit')}判定依据</h3>
    <span class="step">第 ${h(r.stepId || state.selected+1)} 步</span>
    <div class="spacer"></div>
    ${r.audit.confirmable?'<button id="approve" class="link">'+icon('audit')+'人工确认</button>':''}
    <button id="full-trace" class="link">详细依据${icon('right')}</button>
    <button id="edit" class="link">${icon('edit')}编辑参数</button>
  </div>
  <div class="detail-body">
    <div class="verdict"><strong>${h(r.code || '—')}</strong>
      <div><b>${h(family?.名称 || '类别待判定')}</b><small>${h((r.finalCode?'已确认':r.code?'暂定':r.actionFamily==='PROC'?'过程':'阻断')+' · '+(ids || '待核对'))}</small></div>
    </div>
    <div class="detail-note"><b>${showDefaults ? '待核实的假设' : r.actionFamily==='PROC' ? '过程说明' : question ? '核对原因' : '判定条件'}</b>
      <div title="${h(shortText)}" class="clamp">${h(shortText)}</div>
    </div>
  </div>`;
  $('full-trace').onclick = () => {
    const html = `<div class="trace">
      ${lineStatus(r)}
      <dl>${fields.filter(([,value])=>value).map(([label,value])=>`<dt>${label}</dt><dd>${h(value)}</dd>`).join('')}</dl>
      ${traceHtml(r.trace || {})}
      ${s.observations.length ? '<h3>模型观察</h3>'+s.observations.map(o=>`<p><b>${h(o.segmentId)} [${o.start}, ${o.end})</b>　${h(o.quote)}<br>${h([o.verb,o.object,o.completion,o.relation].filter(Boolean).join(' · '))}${o.rejected.length?'　已剔除 '+h(o.rejected.map(k=>({target:'目标',actor:'主体',origin:'起点',hand:'手别',object:'对象',verb:'动词',count:'次数',distance:'距离',direction:'方向',tool:'工具'})[k]||k).join('、')):''}</p>`).join(''):''}
      ${evidence.length ? '<h3>规则明细</h3>'+evidence.map(rule=>`<p>${h(rule)}</p>`).join('') : ''}
      ${sourceRefs.length ? '<h3>原始片段</h3>'+sourceRefs.map(seg=>`<p><b>${h([seg.id,seg.station,seg.stepId,seg.timestamp,seg.hand].filter(Boolean).join(' · '))}</b><br>${h(seg.text)}</p>`).join(''):''}
    </div>`;
    callbacks.openTrace(html);
  };
  if($('approve')) $('approve').onclick=()=>{
    const list=inputs();
    const current=state.selected;
    callbacks.openTrace(`<div class="trace">
      <h3>确认第 ${h(r.stepId)} 步 · ${h(r.code)}</h3>
      <div class="quote">${h(r.sourceText)}</div>
      <p>${h(r.standardDescription)}</p>
      <p>数量 ${h(r.quantity)}　频率 ${h(r.frequency)}　${h(pairs(r.parameters))}</p>
      <p class="review-message">${h(assumptions || '当前参数均已提供')}。请逐项核实后再计入。</p>
      <footer class="actions"><button data-close>返回</button><button class="primary" id="approve-now">确认并重新审核</button></footer>
    </div>`);
    $('approve-now').onclick=()=>{
      list[current].confirmation=r.audit.fingerprint;
      callbacks.recode(list,current);
    };
  };
  $('edit').onclick=()=>callbacks.edit(state.selected);
}
let callbacks;
export function renderRows() {
  const {rows}=state;
  state.selected = Math.max(0,Math.min(state.selected,rows.length-1));
  $('row-count').textContent=rows.length+' 条';
  $('result-rows').innerHTML=rows.map(tableRow).join('');
  $('empty').hidden=!!rows.length;
  const skipped=state.excluded;
  const blocked=rows.filter(r=>r.audit.issues.length).length, ready=rows.filter(r=>r.eligible).length;
  const pending=rows.filter(r=>r.code&&!r.eligible).length;
  $('empty').querySelector('strong').textContent=skipped.length?'无独立计码行。查看上方排除依据。':'输入动作并开始转换，或插入一条动作';
  $('review-bar').hidden=!(skipped.length || rows.length);
  $('review-count').textContent=[ready+' 条可计入',pending?pending+' 条待核实':'',blocked?blocked+' 条阻断':'',rows.length-ready-pending-blocked?(rows.length-ready-pending-blocked)+' 条过程':''].filter(Boolean).join('　');
  $('show-excluded').hidden=!skipped.length;
  $('show-excluded').textContent='排除依据 '+skipped.length+' 条 ›';
  $('show-excluded').onclick=()=>callbacks.openTrace(`<div class="trace"><h3>仅保留证据，不计入工时</h3>
    ${skipped.map(e=>`<p><b>${h(e.completion)} · ${h(e.segmentId)} [${e.start}, ${e.end})</b><br>${h(e.quote)}<br>${h(e.ruleIds.join(' / '))}　${h(e.reason)}</p>`).join('')}</div>`);
  $('export').disabled=$('recode').disabled=!rows.length && !skipped.length;
  document.querySelector('[data-export=csv]').disabled=!rows.length;
  detail();
}

export function selectRow(index) {
  if (index === state.selected || !state.rows[index]) return;
  $('result-rows').querySelector('tr[aria-selected=true]')?.setAttribute('aria-selected','false');
  state.selected=index;
  $('result-rows').children[index].setAttribute('aria-selected','true');
  detail();
}

export function setCategory(action, value) {
  if (action.actionFamily===value) return;
  action.actionFamily=value;
  const keep = state.config.rules.执行策略?.参数字段 || {A:['重量档','重量kg','难搬','抓取','放置','距离档','距离cm'],P:['放置','距离档','距离cm'],H:['放置','距离档','距离cm'],B:['距离档','距离cm'],Z:['距离档','距离cm']};
  action.parameters=Object.fromEntries(Object.entries(action.parameters??{}).filter(([k])=>k!=='类型' && keep[value]?.includes(k)));
  action.ruleHints=[];
  // Reuse clear type evidence when the operator switches back to the original family.
  const type=state.rows[state.selected]?.semantics?.known?.类型;
  if(type && state.config.rules.编码.条件表.some(r=>r.类别===value && r.条件.类型===type)) action.parameters.类型=type;
}

export function wireResults(actions) {
  callbacks=actions;
  const table=$('result-rows');
  table.addEventListener('focusin',event=>{selectRow(Number(event.target.closest('tr').dataset.index));});
  table.addEventListener('click',event=>{
    const tr=event.target.closest('tr');
    if(!tr) return;
    const index=Number(tr.dataset.index);
    selectRow(index);
    if(event.target.closest('[data-edit]')) actions.edit(index);
    if(event.target.closest('.code,.sequence')) $('full-trace').click();
  });
  table.addEventListener('keydown',event=>{
    if(event.isComposing || !event.target.dataset.col) return;
    if(event.key==='Escape'){
      event.target.value=event.target.defaultValue ?? event.target.value;
      event.target.blur();
    }
    if(event.key==='Enter' && !event.shiftKey && event.target.tagName!=='SELECT'){
      event.preventDefault();
      event.target.blur();
    }
  });
  table.addEventListener('change',event=>{
    const field=event.target;
    const key=field.dataset.col;
    if(!key) return;
    const index=Number(field.closest('tr').dataset.index);
    const list=inputs(), action=list[index];
    if(key==='actionFamily'){
      if (!action.standardDescription) action.standardDescription=state.rows[index].standardDescription;
      setCategory(action,field.value);
    } else if (key==='standardDescription'){
      if(!field.value.trim()){field.value=field.defaultValue; return;}
      action.standardDescription=field.value.trim();
      action.reparse=true;
    } else {
      if(field.value!=='' && (!field.checkValidity() || field.valueAsNumber<=0)){
        field.value=field.defaultValue; actions.error('数量和频率应大于零。'); return;
      }
      action[key]=field.value===''?null:field.valueAsNumber;
    }
    actions.recode(list,index);
  });
}

