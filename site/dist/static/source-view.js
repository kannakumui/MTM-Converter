import {$,escape as h,state,options,openPanel,closePanel,alertUser} from './common.js';
import {showSource} from './workbench.js';

const names={text:'自然语言',scope:'局部重析',bank:'标准题目表',study:'学习中心',table:'普通表格',json:'结构化数据',worksheet:'工作表'};
const caches={memory:'本机结果缓存',fresh:'本次解析',history:'历史复算',edit:'编辑复算',scope:'局部复算'};
export function statsMarkup(info){
  if(!info)return '';
  const current=$('filters').querySelector('[aria-pressed=true]')?.dataset.filter||'all';
  const filter=({all:'全部',review:'待核对',approved:'已确认'})[current];
  const stats=[['原文',info.sourceCount],['分句',info.fragments],['事件',info.events],['计码单元',info.units],
    ['正式',info.formal],['含候选',info.candidates],['待核',info.pending],['排除',info.excluded]];
  const extra=[names[info.path],caches[info.cache],info.cache==='fresh'&&info.reusedEvents?'复用 '+info.reusedEvents+' 个前序事件':'',
    info.recovered?'局部恢复 '+info.recovered+' 项':'','筛选 · '+filter,info.reason];
  return '<div class="src-stats">'+stats.map(([name,n])=>'<span>'+name+' <b>'+h(n)+'</b></span>').join('')+
    '<small>'+h(extra.filter(Boolean).join('　'))+'</small></div>';
}
export function evidenceLabel(e){
  return e.originalEvidence?.map(p=>(p.line?'第 '+p.line+' 行 · ':'')+p.segmentId+' ['+p.start+', '+p.end+')　'+p.quote).join(' ／ ')||
    [e.segmentId||e.sourceSegmentId,e.quote].filter(Boolean).join('　');
}

const pick=(el,points,a,b)=>{
  // Python anchors use Unicode code points. Browser selections use UTF-16 units.
  const pos=i=>points.slice(0,i).join('').replace(/\r\n?/g,'\n').length;
  el.focus();
  el.setSelectionRange(pos(a),pos(b));
  // Do not rewrite the source or disturb the undo stack to scroll.
  const visible=Math.max(1,el.clientHeight/parseFloat(getComputedStyle(el).lineHeight||'22'));
  if(el.scrollHeight>el.clientHeight){
    const lines=el.value.split('\n');
    const ratio=lines.length>visible?el.value.slice(0,pos(a)).split('\n').length/lines.length:pos(a)/Math.max(1,el.value.length);
    el.scrollTop=Math.max(0,el.scrollHeight*ratio-el.clientHeight/2);
  }
};

export function showBoundaries({stale,apply,rerun}){
  const map=state.sourceMap,info=state.analysis?.diagnostics?.input;
  if(!map?.blocks?.length)return alertUser('该记录没有可定位的原文，请重新转换。');
  const stillCurrent=()=>!stale&&state.sourceMap===map;
  const missing=new Set(info?.unresolvedIds||[]);
  const current=state.rows[state.selected]?.input.segmentIds?.[0];
  const focus=map.spans[missing.values().next().value||current]?.parentId;
  const blocks=map.blocks,parts=new Map(),events=new Map(),rows=new Map(),excluded=new Map();
  function add(table,id,item){
    if(!table.has(id))table.set(id,[]);
    table.get(id).push(item);
  }
  for(const s of state.segments)add(parts,map.spans[s.id]?.parentId,s);
  for(const e of state.events)add(events,e.sourceSegmentId,e);
  for(const e of state.excluded)add(excluded,e.segmentId,e);
  state.rows.forEach((r,i)=>r.input.segmentIds.forEach(id=>add(rows,id,{r,i})));
  let index=Math.max(0,blocks.findIndex(b=>b.id===focus));
  const choices=blocks.map((b,i)=>[i,[i+1,b.stepId||b.id,(parts.get(b.id)||[]).some(s=>missing.has(s.id))?'待核':'',b.text.slice(0,36)].filter(Boolean).join(' · ')]);
  // An imported converter workbook is a snapshot. Its JSON is never edited as free text.
  const locked=stale||state.resultMode==='recode'&&state.lastInput?.format==='json';
  openPanel('断句与原文定位',statsMarkup(info)+
    (locked?'<p class="review-message caution">'+(stale?'原文已变化，以下是上次结果。':'导入的工作表仅供核对。继续调整断句时，请使用原文。')+'</p>':'')+
    '<div class="src-bar"><label for="src-choose">原文片段</label><select id="src-choose">'+options(choices,index)+'</select></div>'+
    '<div id="src-body"></div>','source-panel');
  $('src-choose').onchange=()=>{index=Number($('src-choose').value);draw()};
  function draw(){
    const b=blocks[index],list=parts.get(b.id)||[],points=Array.from(b.text);
    const edges=list.map(s=>map.spans[s.id]);
    const originals=map.parts[b.id];
    const initial=edges.slice(1).map(e=>e.start);
    let cuts=[...initial];
    const manual=Object.hasOwn(map.cuts,b.id);
    const applyHere=async reset=>{
      if(!stillCurrent()||locked)return;
      const next={...map.cuts};
      if(reset)delete next[b.id];
      else Object.defineProperty(next,b.id,{enumerable:true,value:cuts});
      closePanel();await apply(next);
    };
    const trace=(s,i)=>{
      const edge=edges[i];
      const raw=points.slice(edge.start,edge.end).join('');
      const linked=rows.get(s.id)||[],ev=events.get(s.id)||[],omit=excluded.get(s.id)||[];
      const problem=missing.has(s.id);
      return '<section class="src-unit'+(problem?' unresolved':'')+'">'+
        '<div class="src-row"><b>分句 '+(i+1)+'</b><span>'+h(edge.reason)+(edge.ambiguous?' · 边界待核':'')+'</span>'+
        '<button class="link" data-pos="'+i+'">定位</button>'+
        (map.raw!=null&&!stale?'<button class="link" data-jump="'+i+'">回到原文</button>':'')+
        (locked?'':'<button class="link" data-analyze="'+i+'">局部重析</button>')+'</div>'+
        '<div class="src-raw">'+h(raw)+'</div>'+
        (s.text!==raw?'<p>解析副本　'+h(s.text)+'</p>':'')+
        ev.map(e=>'<p>事件　'+h([e.hand,e.originalVerb,e.objectName||e.object,e.executionStatus,e.relation].filter(Boolean).join(' · '))+
          '<small>'+h(evidenceLabel(e))+'</small></p>').join('')+
        linked.map(({r,i})=>'<p class="src-dest">'+h([r.stepId||'第 '+(i+1)+' 项',r.standardDescription,r.finalCode||r.code&&'候选 '+r.code||r.reviewLevel,r.codingUnit?.decision].filter(Boolean).join(' · '))+
          '<small>'+h(r.codingUnit?.basis||r.reviewReason)+'</small></p>').join('')+
        omit.map(e=>'<p>不计码　'+h(e.reason||e.completion)+'<small>'+h(evidenceLabel(e))+'</small></p>').join('')+
        (problem?'<p class="src-missing">未找到可靠的计码去向，请核对原文或调整边界。</p>':'')+'</section>';
    };
    $('src-body').innerHTML='<textarea rows="3" readonly id="src-block" aria-label="原文，点击定位断句位置"></textarea>'+
      '<small class="src-parts">'+h(originals.map(p=>p.id).join('、'))+' · 位置按原文字符计算，含起点、不含终点</small>'+
      (locked?'':'<details id="src-edit"><summary>调整边界'+(manual?' · 已手动调整':'')+'</summary>'+
      '<div class="src-row"><button id="src-add">在光标处分开</button><button id="src-reset" '+(manual?'':'disabled')+'>恢复自动断句</button>'+
      '<button class="primary" id="src-apply" disabled>应用并重析</button></div><div id="src-cuts"></div></details>')+
      '<div class="src-list">'+list.map(trace).join('')+'</div>';
    const area=$('src-block');
    area.value=b.text;
    function drawCuts(){
      const ends=[0,...cuts,points.length];
      $('src-cuts').innerHTML=ends.slice(1).map((end,i)=>'<div><span>'+h(points.slice(ends[i],end).join(''))+'</span>'+
        (i<cuts.length?'<button class="link" data-join="'+i+'">与下段合并</button>':'')+'</div>').join('');
      $('src-apply').disabled=String(initial)===String(cuts);
    }
    if(!locked){
      $('src-add').onclick=()=>{
        const cursor=Array.from(area.value.slice(0,area.selectionStart)).length;
        const left=Math.max(0,...cuts.filter(n=>n<=cursor)),right=Math.min(points.length,...cuts.filter(n=>n>cursor));
        const valid=(a,b)=>/[\p{L}\p{N}]/u.test(points.slice(a,b).join(''));
        if(!valid(left,cursor)||!valid(cursor,right))return alertUser('请在上方原文中点选两个动作之间的位置。');
        $('dialog-error').hidden=true;
        cuts=[...cuts,cursor].sort((a,b)=>a-b);
        drawCuts();
      };
      $('src-edit').ontoggle=()=>{if($('src-edit')?.open)drawCuts()};
      $('src-reset').onclick=()=>applyHere(true);
      $('src-apply').onclick=()=>applyHere(false);
    }
    $('src-body').onclick=event=>{
      const d=event.target.closest('button')?.dataset;
      if(!d)return;
      if(d.join!=null){cuts.splice(Number(d.join),1);drawCuts()}
      if(d.analyze!=null&&stillCurrent()){
        closePanel();rerun(list[d.analyze].id);
      }
      if(d.pos!=null){
        const edge=edges[d.pos];pick(area,points,edge.start,edge.end);
      }
      if(d.jump!=null&&stillCurrent()){
        const edge=edges[d.jump];
        const refs=originals.filter(p=>p.start<edge.end&&p.end>edge.start);
        const interval=refs.map(p=>[p,map.originals.find(s=>s.id===p.id)]);
        const [first,start]=interval[0]||[],[last,end]=interval.at(-1)||[];
        if(start?.start==null||end?.start==null||map.raw!==$('source').value)return pick(area,points,edge.start,edge.end);
        closePanel();showSource(true,false);
        pick($('source'),Array.from(map.raw),start.start+Math.max(0,edge.start-first.start),end.start+Math.min(last.end,edge.end)-last.start);
      }
    };
  }
  draw();
}
