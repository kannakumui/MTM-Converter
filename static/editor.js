import { $, state, escape as h, copy, openPanel, buttons, families, pickOptions, placeOptions,
  weightOptions, distanceOptions, numberField, choice, alertUser } from './common.js';
import { inputs, setCategory } from './results.js';

const typeLabels = {
  '一个动作':'一个动作', '动作次序':'动作次序', '移回和一个动作':'移回和一个动作', '固定或松开':'固定或松开',
  '行走或符合条件的转身及台阶':'行走、转身或台阶', '弯腰、蹲下或跪下含直起':'弯腰、蹲下或跪下含直起',
  '坐下和站起':'坐下和站起'
};
const numberOrNull = id => $(id)?.value ? $(id).valueAsNumber : null;
const cleanIds = list => list.map(item=>({...item,stepId:''}));
const newInput = () => ({
  station:$('station').value.trim(),segmentIds:[],groupId:'1',stepId:'',parameters:{},
  actionFamily:'',quantity:null,frequency:null,sourceText:'',standardDescription:'',evidence:'explicit',issue:''
});

function parameterFields(family, parameters) {
  const p=parameters??{};
  const d=state.config.defaults;
  const fields=[];
  if (family==='A') fields.push(
    numberField('mass','实测重量（kg）',p.重量kg,'未提供'),
    choice('mass-band','重量档',weightOptions,p.重量档,'自动 · 默认'+d.重量档),
    choice('grip','抓取难度',pickOptions,p.抓取,'默认 · '+d.抓取),
    choice('bulky','难以搬动',[['true','是'],['false','否']],p.难搬,'未说明')
  );
  if (['A','P','H'].includes(family)) fields.push(choice('placement','放置精度',placeOptions,p.放置,'默认 · '+d.放置));
  if (['B','Z','K'].includes(family)) {
    const types = [...new Set(state.config.rules.编码.条件表.filter(r=>r.类别===family).map(r=>r.条件.类型))];
    fields.push(choice('subtype','动作类型',types.map(t=>[t,typeLabels[t] || t]),p.类型,family==='B'?'默认 · '+d.B类型:'请选择'));
  }
  if (['A','P','H','B','Z'].includes(family)) fields.push(
    numberField('distance','有效距离（cm）',p.距离cm,'未提供'),
    choice('distance-band','距离档',distanceOptions,p.距离档,'自动 · 默认 '+d.距离档)
  );
  $('param-grid').innerHTML=fields.join('');
  if(family==='Z') {
    const adjust = () => {
      $('distance').parentElement.hidden=$('distance-band').parentElement.hidden=$('subtype').value==='固定或松开';
    };
    $('subtype').onchange=adjust;
    adjust();
  }
}

function paramValues() {
  const parameters={};
  for (const [id,key] of Object.entries({mass:'重量kg','mass-band':'重量档',grip:'抓取',bulky:'难搬',
    placement:'放置',subtype:'类型',distance:'距离cm','distance-band':'距离档'})) {
    const node=$(id);
    if (!node || node.parentElement.hidden || !node.value) continue;
    parameters[key] = node.type==='number' || key==='距离档' ? Number(node.value) :
      key==='难搬' ? node.value==='true' : node.value;
  }
  return parameters;
}

export function editAction(index, recode, adding = false) {
  const list=inputs();
  const row=state.rows[index];
  const item=adding ? newInput() : list[index];
  if(adding && row) {item.station=row.station; item.groupId=row.groupId;}
  const phrase=adding?'':row.standardDescription;
  const needsReview = item.issue || item.evidence!=='explicit';
  const issue=adding?'':(row.reviewReason || item.issue || '');
  const evidenceNames={negated:'原文含否定',inferred:'待确认的补全',uncertain:'动作有待核实'};
  openPanel(adding?'插入动作':'编辑动作 · '+row.stepId,`
    <form id="action-form">
      <div class="fields">
        <label class="field">工站<input id="edit-station" maxlength="128" value="${h(item.station)}"></label>
        <label class="field">大步骤编号<input id="edit-group" required maxlength="80" value="${h(item.groupId || '1')}"></label>
        <label class="field wide">原始动作描述<textarea id="edit-source" required rows="2" ${adding?'':'readonly'}>${h(item.sourceText || (!adding && row.sourceText) || '')}</textarea></label>
        <label class="field wide">MTM 标准动作描述<textarea id="edit-phrase" rows="2" placeholder="可留空，按原始描述解析">${h(phrase)}</textarea></label>
        <label class="field">动作类别<select id="edit-family">${families(item.actionFamily,true)}</select></label>
        <label class="field">手别<input id="edit-hand" value="${h(item.hand)}" placeholder="原文未说明"></label>
        ${numberField('edit-q','数量',item.quantity,adding?state.config.defaults.数量:row.quantity)}
        ${numberField('edit-f','频率',item.frequency,adding?state.config.defaults.频率:row.frequency)}
      </div>
      <div id="param-grid" class="fields"></div>
      <div id="edit-note" class="hint"></div>
      ${issue?`<div class="review-message">${h(issue)}</div>`:''}
      ${needsReview?`<label class="check"><input id="clear-issue" type="checkbox"><span>已核实动作和类别，解除“${h(evidenceNames[item.evidence] || '待核实')}”限制</span></label>`:''}
      <label class="check" id="reparse-label" hidden><input type="checkbox" id="parse-phrase"><span>根据新描述自动重新解析类别和动作信息</span></label>
      ${buttons('保存并重新编码')}
    </form>`);
  const family=$('edit-family');
  function changeFields() {
    parameterFields(family.value,family.value===item.actionFamily?item.parameters:{});
    $('edit-note').textContent=state.config.rules.句型[family.value]?.距离依据 || '可根据原始描述自动解析，或手动指定动作类别。';
  }
  changeFields();
  family.onchange=()=>{
    changeFields();
    $('parse-phrase').checked=false;
  };
  $('edit-phrase').oninput=()=>{
    const changed=$('edit-phrase').value.trim()!==phrase;
    $('reparse-label').hidden=!changed;
    $('parse-phrase').checked=changed && family.value===item.actionFamily;
  };
  $('action-form').onsubmit=event=>{
    event.preventDefault();
    const editedPhrase=$('edit-phrase').value.trim();
    const action=copy(item);
    const q=numberOrNull('edit-q'),f=numberOrNull('edit-f');
    if (q===0 || f===0) return alertUser('数量和频率应大于零。');
    if(adding && !$('edit-source').value.trim()) return alertUser('请填入原始动作。');
    setCategory(action,family.value);
    action.station=$('edit-station').value.trim();
    action.hand=$('edit-hand').value.trim();
    action.groupId=$('edit-group').value.trim();
    if(adding) action.sourceText=$('edit-source').value.trim();
    if(adding || editedPhrase!==phrase || family.value!==item.actionFamily) action.standardDescription=editedPhrase;
    action.quantity=q;
    action.frequency=f;
    action.parameters=paramValues();
    if($('clear-issue')?.checked){
      action.evidence='explicit';
      action.issue='';
    }
    action.reparse=$('parse-phrase').checked || (adding && !family.value);
    if(action.reparse && !action.standardDescription) action.standardDescription=action.sourceText;
    const next=adding ? (row ? index+1 : 0) : index;
    const updated=list.slice();
    updated.splice(next,adding ? 0 : 1,action);
    const renumber=adding || item.groupId!==action.groupId || action.station!==item.station;
    recode(renumber?cleanIds(updated):updated,next);
  };
  if(adding) $('edit-source').focus();
}

function reframed(original,phrase) {
  return {
    ...newInput(),station:original.station,groupId:original.groupId,
    timestamp:original.timestamp,hand:original.hand,parallelGroup:original.parallelGroup,
    segmentIds:original.segmentIds,sourceText:original.sourceText,
    standardDescription:phrase,reparse:true,evidence:original.evidence,issue:original.issue
  };
}

export function splitAction(recode) {
  const i=state.selected;
  const row=state.rows[i];
  const list=inputs();
  openPanel('拆分动作 · '+row.stepId,`<form id="split-form">
    <div class="quote">${h(row.sourceText)}</div>
    <label class="field">每行输入一条独立动作
      <textarea id="split-value" rows="5" required>${h(row.standardDescription)}</textarea>
    </label>
    <p class="hint">拆分后保留原始片段，并按每行的描述重新解析。请复核数量和参数。</p>
    ${buttons('拆分并重新编码')}
  </form>`);
  $('split-form').onsubmit=event=>{
    event.preventDefault();
    const lines=$('split-value').value.split(/\r?\n/).map(l=>l.trim()).filter(Boolean);
    if(lines.length<2) return alertUser('需要至少两行独立动作。');
    const updated=list.slice();
    updated.splice(i,1,...lines.map(phrase=>reframed(list[i],phrase)));
    recode(cleanIds(updated),i);
  };
}

export function mergeActions(recode) {
  const i=state.selected;
  const list=inputs();
  const neighbors=[i+1,i-1].filter(n=>list[n] && list[n].station===list[i].station && list[n].groupId===list[i].groupId);
  if(!neighbors.length) return alertUser('请选择同一工站、同一大步骤内的相邻动作。');
  openPanel('合并相邻动作',`<form id="merge-form">
    ${choice('neighbor','与所选动作合并',neighbors.map(n=>[n,(n<i?'上一行':'下一行')+' · '+state.rows[n].stepId]),neighbors[0])}
    <div class="quote" id="merge-source"></div>
    <label class="field">合并后的标准动作描述<textarea id="merge-value" required rows="3"></textarea></label>
    <p class="hint">请写成一个独立动作。合并后保留原始片段，按新描述重新解析。</p>
    ${buttons('合并并重新编码')}
  </form>`);
  const first=()=>Math.min(i,Number($('neighbor').value));
  function update() {
    const pair=state.rows.slice(first(),first()+2);
    $('merge-source').textContent=pair.map(row=>row.sourceText).join('\n');
    $('merge-value').value=pair.map(row=>row.standardDescription.replace(/[，。；]+$/,'')).join('，')+'。';
  }
  update();
  $('neighbor').onchange=update;
  $('merge-form').onsubmit=event=>{
    event.preventDefault();
    const start=first();
    const [a,b]=list.slice(start,start+2);
    if(!$('merge-value').value.trim()) return alertUser('请填写合并后的标准动作描述。');
    const action=reframed(a,$('merge-value').value.trim());
    action.segmentIds=[...new Set([...a.segmentIds,...b.segmentIds])];
    action.sourceText=[...new Set([a.sourceText,b.sourceText])].join('\n');
    if(b.evidence!=='explicit' || b.issue) {
      action.evidence='uncertain';
      action.issue=[a.issue,b.issue].filter(Boolean).join('；') || '原动作含未确认信息，请人工复核。';
    }
    const updated=list.slice();
    updated.splice(start,2,action);
    recode(cleanIds(updated),start);
  };
}

export function deleteAction(recode) {
  const i=state.selected, row=state.rows[i], list=inputs();
  openPanel('删除第 '+row.stepId+' 步？',`<form id="delete-form"><div class="quote">${h(row.standardDescription)}</div>
    <p>从结果表移除这条动作并重新编号，原始输入保留。</p>${buttons('删除动作')}</form>`,'danger');
  $('delete-form').onsubmit=event=>{
    event.preventDefault();
    const updated=list.filter((_,index)=>index!==i);
    recode(cleanIds(updated),Math.min(i,updated.length-1));
  };
}

