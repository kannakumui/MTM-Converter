// The worker indexes quotes in Unicode code points. Keep those offsets through manual cuts.
export function splitEvidence(events, text) {
  const lines=text.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
  if(lines.length<2) throw Error('请至少划分两行原文证据。');
  const compact=x=>x.replace(/\s+/gu,'');
  if(compact(lines.join(''))!==compact(events.map(e=>e.quote).join('')))
    throw Error('原文证据只允许调整换行。请在下方填写改写后的标准句。');

  let group=0, remaining=Array.from(compact(lines[0])).length;
  const spans=lines.map(()=>[]);
  for(const event of events) {
    const chars=Array.from(event.quote);
    let start=null;
    function flush(end) {
      if(start==null) return;
      while(end>start && !chars[end-1].trim()) end--;
      spans[group].push({segmentId:event.segmentId,start:event.start+start,end:event.start+end,
        quote:chars.slice(start,end).join('')});
      start=null;
    }
    chars.forEach((c,n)=>{
      if(!c.trim()) return;
      start??=n;
      if(--remaining===0) {
        flush(n+1);
        if(++group<lines.length) remaining=Array.from(compact(lines[group])).length;
      }
    });
    flush(chars.length);
  }
  return spans;
}

export function sourceLinks(original,spans) {
  if(!original.segmentIds.length) return {sourceText:spans.map(x=>x.quote).join('，')};
  const segmentIds=[...new Set(spans.map(x=>x.segmentId))];
  return {
    segmentIds, fragments:spans.map(e=>[e.segmentId,e.quote]),
    evidenceUnits:(original.evidenceUnits||[]).filter(u=>segmentIds.includes(u.segmentId)||!original.segmentIds.includes(u.segmentId)),
    aiUnits:(original.aiUnits||[]).filter(u=>spans.some(e=>e.segmentId===u.segmentId &&
      (!u.quote || e.quote.includes(u.quote) || String(u.quote).includes(e.quote)))),
    observations:(original.observations||[]).filter(o=>spans.some(e=>
      e.segmentId===o.segmentId && e.start<=o.start && o.end<=e.end))
  };
}
