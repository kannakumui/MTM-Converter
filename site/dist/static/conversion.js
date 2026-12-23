import {$,state} from './common.js';
import {renderLiveRows} from './results.js';
import {setWorkbench} from './workbench.js';

// A provisional worksheet stays separate from user edits, local history, and
// the authoritative snapshot owned by the engine. Commit only on final audit.
let live;
export function previewSheet() { return live; }
export function provisionalBlob(format) {
  const {sheet:s,pending,failed,csv}=live;
  if(format==='csv')return new Blob([csv],{type:'text/csv;charset=utf-8'});
  const rows=s.rows.map(({industrial,context,...row})=>({...row,
    context:Object.fromEntries(Object.entries(context||{}).map(([side,part])=>[side,part.ref||'']))}));
  const json={schema:'mtm-converter/1',ruleVersion:s.version,defaults:state.config.defaults,
    timing:s.timing,segments:s.segments,rows,objects:s.objects,objectStates:s.objectStates,
    semanticActions:s.semanticActions,unmapped:s.unmapped,excluded:s.excluded,analysisIncomplete:true,
    pendingIds:[...pending],failedIds:[...failed],analysis:null,diagnosticScope:'初步候选，正在分析，尚未经最终审核'};
  return new Blob([JSON.stringify(json)],{type:'application/json;charset=utf-8'});
}

const hasCandidate=rows=>rows.some(r=>r.code||r.candidateCode||r.candidates?.length||r.alternatives?.some(a=>a.code));
function nextFrame(callback) {
  if(document.hidden)return;
  // Timestamp at the first visible frame containing the updated table. This
  // is a browser frame boundary, not a measurement of the display hardware.
  requestAnimationFrame(()=>{if(!document.hidden)callback()});
}
function collect(d,sheet,start,firstMs,exportMs){
  const totalMs=performance.now()-start;
  const failed=d.failedIds?.length||0;
  const partial=Boolean(failed||d.fallback||d.partialFallback||!d.success);
  const batches=(d.batches||[]).filter(b=>!b.reused);
  const stats=d.cached?[]:batches.map(b=>b.runtime).filter(Boolean);
  const learned=new Set(d.learnedIds||[]);
  const used=(sheet.learning?.hits||d.learning?.hits||[]).filter(h=>h.used||h.fastSegmentIds?.length);
  if(!d.modelIds)for(const hit of used)for(const id of hit.usedSegmentIds||[])learned.add(id);
  const reason=[...new Set(batches.flatMap(b=>[b.error,b.runtime?.fallbackReason,
    b.runtime?.truncated?'输出达到窗口上限':'',b.invalidIds?.length?'部分证据未能定位':'']).filter(Boolean))].join(' · ');
  const segments=new Set(d.inferredIds||[]);
  const events=(sheet.semanticActions||[]).filter(e=>segments.has(e.sourceSegmentId));
  state.performance={firstMs,totalMs,exportMs,partial,failed,stats,fromCache:!!d.cached,calls:d.callCount,
    mode:d.mode,firstGeneratedMs:d.cached?null:d.firstGeneratedMs,
    localMs:d.timings?.baseline,combineMs:d.timings?.combine,validationMs:d.timings?.validation,
    requested:d.requestedIds?.length,inferred:segments.size,modelEvents:events.length,
    restored:d.reusedIds?.length,review:d.status==='部分语义待复核',
    segments:sheet.segments.length,rows:sheet.rows.length,
    excluded:sheet.rows.filter(r=>r.input.noCount).length,
    reason:d.cached?'':reason||(partial?d.status:''),learningHits:new Set(sheet.rows.flatMap(r=>r.memory?.ids||[])).size,
    route:{local:d.localIds?.length??Math.max(0,sheet.segments.length-learned.size-(d.modelIds?.length||0)),
      learned:learned.size,model:d.modelIds?.length??(d.callCount?sheet.segments.length:0)}};
  const status=partial?(d.fallback?'本地候选 · 未完成':'局部分析未完成'):d.cached?'复用结果':d.status==='部分语义待复核'?d.status:d.callCount?'AI 分析完成':'转换完成';
  setWorkbench({failed,status,elapsedMs:totalMs});
  return totalMs;
}

export function tracking(start,progress,retry=false){
  let firstMs=null,closed=false,scheduled=false;
  const mark=rows=>{
    if(scheduled||!hasCandidate(rows))return;
    scheduled=true;
    nextFrame(()=>{if(!closed) firstMs=performance.now()-start});
  };
  $('row-actions').open=$('report').open=false;
  $('export').disabled=true;
  setWorkbench({failed:0,status:'',elapsedMs:null});
  return {
    show(p){
      if(closed)return;
      progress.show(p);
      if(p.stage==='preview'&&p.sheet){
        // A selective retry keeps already audited model rows on screen.
        const sheet=p.sheet;
        live={sheet,observations:new Map(),pending:new Set(p.pendingIds),failed:new Set(p.failedIds),csv:p.csv,exportMs:null,retry};
        renderLiveRows(sheet.rows,live.pending,live.failed);
        mark(sheet.rows);
      }else if(p.stage==='embedded'&&live){
        for(const id of p.changedIds||[])live.pending.delete(id);
        live.failed=new Set(p.failedIds);
        for(const [id,verb,object,goal] of p.updates||[]){
          const facts=live.observations.get(id)||new Set();
          facts.add(verb+(object||'')+(goal?' · '+goal:''));
          live.observations.set(id,facts);
        }
        if(p.sheet)live.sheet=p.sheet;
        if(p.csv)live.csv=p.csv;
        renderLiveRows(live.sheet.rows,live.pending,live.failed,live.observations);
        mark(live.sheet.rows);
        setWorkbench({failed:live.failed.size});
      }
    },
    mark,
    finish(sheet){
      const d=sheet.diagnostics;
      return collect(d,sheet,start,firstMs,live?.exportMs??null);
    },
    close(committed){
      closed=true;
      live=null;
      if(!committed)setWorkbench({elapsedMs:state.performance?.totalMs??null,
        failed:state.analysis?.diagnostics?.failedIds?.length??0,status:''});
    }
  };
}
