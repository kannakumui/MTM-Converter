// Transactions are queued in edit order. Keep row references for undo; never
// mutate the old worksheet or record automatic recalculation as user knowledge.
import {state,$,toast,alertUser} from './common.js';
import {recordEdit,undoEdit,features} from './corrections.js';
import {project,summarize} from './daily.js';
import {renderRows} from './results.js';
import {setCuts} from './source-input.js';

const entries=[],failed=[];
let chain=Promise.resolve();
function buttons(){
  $('undo-edit').hidden=!entries.length;
  $('retry-save').hidden=!failed.length;
}
export function checkpoint(){
  const {rows,selected,segments,sourceMap,events,matches,objects,objectStates,excluded,unmatchedSpans,lastInput,edited}=state;
  const analysis=state.analysis?{...state.analysis,diagnostics:{...state.analysis.diagnostics,input:{...state.analysis.diagnostics.input}}}:null;
  return {rows,selected,segments,sourceMap,events,matches,objects,objectStates,excluded,unmatchedSpans,analysis,lastInput,edited};
}
export function clearUndo(){entries.length=0;buttons()}
export function flushed(){return chain}
function commit(change){
  chain=chain.then(async()=>{
    if(change.cancelled)return;
    try{
      if(failed.length)throw Error('请按顺序重试保存之前的修改。');
      change.id=await recordEdit(change.before.rows,change.after,change.index,change.kind);
      if(change.id)toast('已保存修改 · 已更新知识库');
      else toast('已保存当前修改');
    }catch(error){
      failed.push(change);
      alertUser('修改仍保留在结果中，知识库尚未保存。'+error.message);
    }finally{buttons()}
  });
  return chain;
}
export function logEdit(before,index,kind){
  const change={before,after:state.rows,index,kind};
  entries.push(change);
  if(entries.length>60)entries.shift();
  buttons();
  return commit(change);
}
function refresh(){
  const result=summarize({rows:state.rows,semanticActions:state.events,diagnostics:state.analysis?.diagnostics});
  state.timing=result.timing;
  renderRows();
}
export function wireUndo(save){
  $('retry-save').onclick=async()=>{
    await chain;
    if(!failed.length)return;
    const list=failed.splice(0);
    $('notice').hidden=true;
    for(const op of list)commit(op);
    buttons();
  };
  $('undo-edit').onclick=async()=>{
    if(state.busy||!entries.length)return;
    $('undo-edit').disabled=true;
    const change=entries.at(-1);
    try{
      await chain;
      if(entries.at(-1)!==change)return;
      if(change.id)await undoEdit(change.id);
      if(entries.at(-1)!==change)return;
      const pos=failed.indexOf(change);
      if(pos>=0)failed.splice(pos,1);
      entries.pop();
      Object.assign(state,change.before);
      if(change.kind==='boundary')setCuts(state.lastInput?.cuts||{});
      refresh();
      save();
      toast('已撤销修改及对应纠正记录');
    }catch(err){alertUser('撤销未完成。'+err.message)}
    finally{buttons();$('undo-edit').disabled=false}
  };
}
export function revise(list,index,kind,edited,hints=[]){
  const before=state.rows;
  const existing=new Map(before.map(r=>[r.input,r]));
  const structural=['split','merge','move','insert','delete'].includes(kind);
  const selected=before[index];
  const byEvent=structural?state.events:[];
  const rows=list.map((input,i)=>{
    let row=existing.get(input);
    if(!row||!edited){
      const modified=edited&&!structural;
      const original=modified?before[i]:!edited?before[i]:null;
      if(edited)input={...input,dailyConfirmed:kind==='confirm',dailySignature:'',confirmation:''};
      if(modified){
        const prev=original.input;
        const manual=input.manualFields||[];
        input.historyFields=(input.historyFields||[]).filter(k=>!manual.includes(k)&&!(k==='mtmCode'&&!input.mtmCode));
        if(input.actionFamily!==prev.actionFamily||input.mtmCode||manual.some(k=>Object.hasOwn(input.parameters||{},k)))input.guessed=false;
      }
      let base=original;
      if(!base){
        const hint=hints[i-index]||{},facts=hint.facts||{};
        const ids=input.segmentIds||[],spans=input.spans||[];
        const factors={...facts.parameters,...input.parameters};
        input={...input,parameters:factors};
        for(const [k,v] of Object.entries(facts)){
          if(k!=='parameters'&&v!==null&&(input[k]==null||input[k]===''))input[k]=v;
        }
        if(hint.notice)input.issue=hint.notice;
        if(hint.excluded&&!input.manualFields?.includes('noCount'))input.noCount=true;
        const hits=ids.flatMap(id=>state.matches?.[id]||[]).filter(h=>!spans.length||spans.some(s=>s.segmentId===h.segmentId&&s.start<h.end&&s.end>h.start));
        const events=byEvent.filter(e=>ids.includes(e.sourceSegmentId)&&
          (!spans.length||spans.some(s=>s.segmentId===e.sourceSegmentId&&e.evidenceSpan?.[0]<s.end&&e.evidenceSpan?.[1]>s.start)));
        base={bpsHits:hits.length?hits:hint.bpsHits||[],parameterSources:hint.parameterSources,industrial:events,semanticActionIds:events.map(x=>x.actionId),originalEvidence:spans,
          trace:{events:spans,relation:kind==='split'?'拆分':kind==='merge'?'合并':'人工新增'}};
        if(!input.actionFamily&&events.length){
          const e=events[0];
          input={...input,object:input.object||e.objectName,verb:input.verb||e.originalVerb,tool:input.tool||e.tool||''};
        }
      }
      row=project(base,input);
      if(modified)row.correctionAnchor=features(original);
    }
    if(structural){
      const stepId=String(i+1);
      if(row.stepId!==stepId)row={...row,stepId,input:{...row.input,stepId}};
    }
    return row;
  });
  state.rows=rows;
  state.selected=Math.max(0,Math.min(index,rows.length-1));
  if(edited)state.edited=true;
  refresh();
}
