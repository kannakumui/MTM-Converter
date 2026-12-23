import {splitEvidence} from './boundaries.js';
import {sourceSummary} from './display.js';
import { $, state, escape as h, openPanel, closePanel, buttons, options, pickOptions, placeOptions,
  weightOptions, distanceOptions, numberField, choice, alertUser } from './common.js';
import { inputs, setCategory, mark, releaseCode } from './results.js';

const typeLabels = {
  '一个动作':'一个动作', '动作次序':'动作次序', '移回和一个动作':'移回和一个动作', '固定或松开':'固定或松开',
  '行走或符合条件的转身及台阶':'行走、转身或台阶', '弯腰、蹲下或跪下含直起':'弯腰、蹲下或跪下含直起',
  '坐下和站起':'坐下和站起'
};
const numberOrNull = id => $(id)?.value ? $(id).valueAsNumber : null;

const newInput = () => ({
  station:$('station').value.trim(),inputMode:$('input-mode').value,segmentIds:[],groupId:'1',stepId:'',parameters:{},
  actionFamily:'',quantity:null,frequency:null,sourceText:'',standardDescription:'',evidence:'explicit',issue:''
});

function parameterFields(family, parameters) {
  const p=parameters??{};
  const d=state.config.defaults;
  const fields=[];
  if (family==='A') fields.push(
    numberField('mass','实测重量（kg）',p.重量kg,'未提供'),
    choice('mass-band','重量档',weightOptions,p.重量档,'自动分档 · 缺项用'+d.重量档),
    choice('grip','抓取难度',pickOptions,p.抓取,'自动 · 缺项默认 '+d.抓取),
    choice('bulky','难以搬动',[['true','是'],['false','否']],p.难搬,'未说明')
  );
  if (['A','P','H'].includes(family)) fields.push(choice('placement','放置精度',placeOptions,p.放置,'自动 · 缺项默认 '+d.放置));
  if (['B','Z','K'].includes(family)) {
    const types = [...new Set(state.config.rules.编码.条件表.filter(r=>r.类别===family).map(r=>r.条件.类型))];
    fields.push(choice('subtype','动作类型',types.map(t=>[t,typeLabels[t] || t]),p.类型,family==='B'?'自动 · 缺项默认 '+d.B类型:'请选择'));
  }
  if (['A','P','H','B','Z'].includes(family)) fields.push(
    numberField('distance','有效距离（cm）',p.距离cm,'未提供'),
    choice('distance-band','距离档',distanceOptions,p.距离档,'自动分档 · 缺项用 '+d.距离档)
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


const roles={verb:'动作动词',object:'操作对象',tool:'工具',hand:'手别',origin:'来源位置',target:'目标位置'};
const normalized=value=>String(value??'').trim();
const read=id=>$(id).value.trim();
const same=(a,b)=>normalized(a)===normalized(b);
const labelFor=(row,index)=>row.stepId||index+1;

export function editAction(index,recode,adding=false) {
  const row=state.rows[index];
  const item=adding?newInput():row.input;
  if(adding && row) {
    item.station=row.station||item.station;
    item.groupId=row.groupId||item.groupId;
  }
  const phrase=adding?'':row.standardDescription||item.standardDescription||'';
  const activeFamily=adding?'':row.actionFamily||item.actionFamily;
  const available=Object.entries(state.config.rules.句型).filter(([k])=>k!=='PROC'||activeFamily==='PROC').map(([k,v])=>[k,k+' · '+v.名称]);
  const visible=adding?{}:{...item.parameters,...row.parameters};
  if(visible.难搬 && item.parameters?.重量档) visible.重量档=item.parameters.重量档;

  openPanel(adding?'插入动作':'编辑动作 · '+labelFor(row,index),`
    <form id="action-form">
      <div class="fields">
        <label class="field">工站<input id="edit-station" maxlength="128" value="${h(item.station)}"></label>
        <label class="field">大步骤编号<input id="edit-group" required maxlength="80" value="${h(item.groupId||'1')}"></label>
        <label class="field wide">原始动作描述<textarea id="edit-source" rows="2" ${adding?'required':'readonly'}>${h(item.sourceText||(!adding&&row.sourceText)||'')}</textarea></label>
        <label class="field wide">标准动作描述<textarea id="edit-phrase" rows="2" placeholder="留空按原始动作解析">${h(phrase)}</textarea></label>
        <label class="field wide">动作类别<select id="edit-family">${options([['','自动匹配'],...available],activeFamily)}</select></label>
        ${Object.entries(roles).map(([key,title])=>`<label class="field">${title}<input id="edit-${key}" value="${h(item[key])}"></label>`).join('')}
        ${numberField('edit-q','数量',adding?null:row.quantity,'自动')}
        ${numberField('edit-f','频率',adding?null:row.frequency,'自动')}
      </div>
      <div id="param-grid" class="fields"></div>
      <div id="edit-note" class="hint"></div>
      <label class="check" id="held-check" hidden><input type="checkbox" id="held" ${item.heldConfirmed?'checked':''}>放置前已持有该对象，放置为独立动作</label>
      <label class="check"><input type="checkbox" id="edit-excluded" ${!adding&&(item.noCount||row.outputState==='不计时')?'checked':''}>不独立计码，保留原文且不计时</label>
      ${!adding?'<details><summary>当前参数来源</summary><p class="hint">'+h(sourceSummary(row)).replaceAll('\n','<br>')+'</p></details>':''}
      ${buttons(adding?'插入并编码':'保存修改')}
    </form>`);
  const family=$('edit-family');
  function changeFields() {
    parameterFields(family.value,activeFamily===family.value?visible:{});
    $('held-check').hidden=family.value!=='P';
    for(const [measure,band] of [['mass','mass-band'],['distance','distance-band']]) {
      const actual=$(measure), grade=$(band);
      if(!actual||!grade) continue;
      actual.oninput=()=>{if(actual.value) grade.value='';};
      grade.onchange=()=>{if(grade.value) actual.value='';};
    }
    $('edit-note').textContent=state.config.rules.句型[family.value]?.距离依据||'可按原始动作自动匹配，也可手动指定动作类别。';
  }
  changeFields();
  family.onchange=changeFields;
  const baseline=paramValues();
  $('action-form').onsubmit=event=>{
    event.preventDefault();
    const next=adding?(row?index+1:0):index;
    const list=inputs(adding?-1:index),action=adding?item:list[index];
    const source=read('edit-source'),description=read('edit-phrase');
    if(adding&&!source) return alertUser('请填入原始动作。');
    if(!read('edit-group')) return alertUser('请填写大步骤编号。');
    const q=numberOrNull('edit-q'),f=numberOrNull('edit-f');
    if(q===0||f===0) return alertUser('数量和频率应大于零。');
    let changed=adding;
    const assign=(key,value,initial=item[key])=>{
      if(same(value,initial)) return;
      action[key]=value;
      mark(action,key,value!=null && value!=='');
      changed=true;
    };
    if(adding) {
      action.sourceText=source;
      list.splice(next,0,action);
    }
    const familyChanged=family.value!==(activeFamily||'');
    if(familyChanged) {
      setCategory(action,family.value);
      changed=true;
    }
    assign('station',read('edit-station'));
    assign('groupId',read('edit-group'),item.groupId||'1');
    for(const key of Object.keys(roles)) assign(key,read('edit-'+key));
    assign('standardDescription',description,phrase);
    assign('quantity',q,adding?null:row.quantity);
    assign('frequency',f,adding?null:row.frequency);
    assign('noCount',$('edit-excluded').checked,!!(item.noCount||!adding&&row.outputState==='不计时'));
    if(family.value==='P') assign('heldConfirmed',$('held').checked,!!item.heldConfirmed);
    const params=paramValues();
    for(const key of new Set([...Object.keys(familyChanged?{}:baseline),...Object.keys(params)])) {
      if(!familyChanged && same(params[key],baseline[key])) continue;
      action.parameters??={};
      if(params[key]==null) delete action.parameters[key];
      else action.parameters[key]=params[key];
      mark(action,key,params[key]!=null);
      releaseCode(action);
      changed=true;
    }
    if(!changed) return closePanel();
    if(adding||!same(description,phrase)||familyChanged) {
      action.reparse=!family.value || (!same(description,phrase)&&!familyChanged);
    }
    action.confirmation='';
    recode(list,next,true,false,null,adding?'insert':'edit');
  };
  if(adding) $('edit-source').focus();
}

// Carry evidence independently of the edited descriptions. Offsets are Unicode
// code-point positions within each original segment.
function spansOf(row) {
  const s=row.input;
  const refs=[s.spans,row.trace?.events,row.originalEvidence].find(list=>list?.some(e=>e.quote));
  if(refs) return refs.filter(e=>e.quote).map(e=>({
    segmentId:e.segmentId||s.segmentIds?.[0]||'',start:e.start??0,
    end:e.end??(e.start??0)+Array.from(e.quote).length,quote:e.quote
  }));
  const text=row.sourceText||s.sourceText||row.standardDescription||'';
  return [{segmentId:s.segmentIds?.[0]||'',start:0,end:Array.from(text).length,quote:text}];
}
function reframed(original,phrase,spans,boundary) {
  return {
    ...newInput(),station:original.station,inputMode:original.inputMode,groupId:original.groupId,
    timestamp:original.timestamp,hand:original.hand,parallelGroup:original.parallelGroup,
    segmentIds:[...new Set(spans.map(e=>e.segmentId).filter(Boolean))],
    fragments:spans.filter(e=>e.segmentId).map(e=>[e.segmentId,e.quote]),
    spans,sourceText:spans.map(e=>e.quote).join(boundary==='merge'?'\n':''),
    standardDescription:phrase,reparse:true,evidence:original.evidence||'explicit',
    analysisSource:'人工调整边界',boundary,manualFields:['standardDescription'],
    ...(original.noCount?{noCount:true}:{})
  };
}
export function splitAction(recode) {
  const i=state.selected,row=state.rows[i];
  const events=spansOf(row);
  openPanel('拆分动作 · '+labelFor(row,i),`<form id="split-form">
    <div class="quote">${h(row.standardDescription)}</div>
    <label class="field">原文证据 · 在动作之间换行
      <textarea id="split-value" rows="5" required aria-describedby="boundary-help">${h(events.map(e=>e.quote).join('\n'))}</textarea>
    </label>
    <p class="hint" id="boundary-help">每行对应一个动作，仅调整换行，保留原字句和顺序。</p>
    <label class="field">标准动作描述（可选）
      <textarea id="split-phrases" rows="3" placeholder="每行与上方原文一一对应，留空按原文解析"></textarea>
    </label>
    <p class="hint">拆分后按新边界重新匹配各行动作与参数。</p>
    ${buttons('拆分动作')}
  </form>`);
  $('split-form').onsubmit=event=>{
    event.preventDefault();
    let groups;
    try {groups=splitEvidence(events,$('split-value').value);}
    catch(error){$('split-value').focus();return alertUser(error);}
    const phrases=$('split-phrases').value.split(/\r?\n/).map(l=>l.trim()).filter(Boolean);
    if(phrases.length && phrases.length!==groups.length) {
      $('split-phrases').focus();
      return alertUser('标准动作描述应与原文证据行数相同，或全部留空。');
    }
    const list=inputs(-1);
    const rows=groups.map((spans,n)=>reframed(row.input,phrases[n]||spans.map(e=>e.quote).join(''),spans,'split'));
    list.splice(i,1,...rows);
    recode(list,i,true,false,null,'split');
  };
}

export function mergeActions(recode) {
  const i=state.selected;
  const neighbors=[i+1,i-1].filter(n=>state.rows[n]);
  if(!neighbors.length) return;
  openPanel('合并相邻动作',`<form id="merge-form">
    ${choice('neighbor','与所选动作合并',neighbors.map(n=>[n,(n<i?'上一行':'下一行')+' · '+labelFor(state.rows[n],n)]),neighbors[0])}
    <div class="quote" id="merge-source"></div>
    <label class="field">合并后的标准动作描述<textarea id="merge-value" required rows="3"></textarea></label>
    <p class="hint">保留两行原文，按新描述重新匹配动作与参数。工站和大步骤沿用前一行。</p>
    ${buttons('合并动作')}
  </form>`);
  const first=()=>Math.min(i,Number($('neighbor').value));
  function update() {
    const pair=state.rows.slice(first(),first()+2);
    $('merge-source').textContent=pair.map(row=>row.sourceText||row.input.sourceText).join('\n');
    $('merge-value').value=pair.map(row=>(row.standardDescription||row.sourceText||'').replace(/[，。；]+$/,'')).join('，')+'。';
  }
  update();
  $('neighbor').onchange=update;
  $('merge-form').onsubmit=event=>{
    event.preventDefault();
    const start=first(),[a,b]=state.rows.slice(start,start+2);
    if(!read('merge-value')) return alertUser('请填写合并后的标准动作描述。');
    const action=reframed(a.input,read('merge-value'),[...spansOf(a),...spansOf(b)],'merge');
    if(['uncertain','negated'].includes(b.input.evidence)) action.evidence=b.input.evidence;
    if(a.input.noCount||b.input.noCount) action.noCount=true;
    const list=inputs(-1);
    list.splice(start,2,action);
    recode(list,start,true,false,null,'merge');
  };
}

export function deleteAction(recode) {
  const i=state.selected,row=state.rows[i];
  openPanel('删除第 '+labelFor(row,i)+' 步？',`<form id="delete-form"><div class="quote">${h(row.standardDescription)}</div>
    <p>从结果表移除这条动作并重新编号，原始输入保留。</p>${buttons('删除动作')}</form>`,'danger');
  $('delete-form').onsubmit=event=>{
    event.preventDefault();
    const list=inputs(-1);
    list.splice(i,1);
    recode(list,i,true,false,null,'delete');
  };
}

