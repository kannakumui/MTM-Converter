// Presentation helpers shared by the editable worksheet and details.
export function fmt(n, frequency=false) {
  if (n == null) return '—';
  if (0 < Math.abs(n) && Math.abs(n) < 1e-6) return Number(n).toExponential(2);
  return n.toLocaleString('zh-CN',{useGrouping:false,maximumFractionDigits:6,minimumFractionDigits:frequency?1:0});
}
export const seconds = n => n==null ? '不计时' : fmt(n)+' 秒';
export function visibleCodes(r) {
  return [...new Set([r.code,r.candidateCode,r.finalCode,...(r.candidates||[]),...(r.alternatives||[])]
    .map(item=>typeof item==='string'?item:item?.code).filter(Boolean))];
}
export const displayCode = r => visibleCodes(r)[0] || '—';
export const confidenceLabel = j => ({HIGH:'高',MEDIUM:'中',LOW:'低',UNKNOWN:'待评估'})[j?.confidence] || '';
export function judgmentFields(j) {
  if(!j) return [];
  return [
    ['判定理由',j.reason],['待核实',j.questions?.join('\n')],['动作特征',j.behavior],
    ['识别方式',j.method],['置信度',confidenceLabel(j)],['建议代码',j.suggestedCode],
    ['规则差异',j.discrepancy],['参考规则',j.ruleReferences?.join(' / ')]
  ];
}
export const valueOf = (r,key) => key==='数量'?r.quantity:key==='频率'?r.frequency:r.parameters?.[key];
export function parameterText(key, v) {
  const label=({重量kg:'重量',距离cm:'距离',重量档:'重量档',距离档:'距离档',类型:'类型'})[key]||key;
  const unit=key==='重量kg'?' kg':key==='距离cm'?' cm':'';
  const val=typeof v==='number'?fmt(v,key==='频率'):typeof v==='boolean'?(v?'是':'否'):v;
  return label+' '+(val??'—')+unit;
}
export function sourceSummary(row) {
  const grouped=new Map();
  for(const [key,source] of Object.entries(row.parameterSources||{})){
    const value=valueOf(row,key);
    if(value==null) continue;
    if(!grouped.has(source))grouped.set(source,[]);
    grouped.get(source).push(parameterText(key,value));
  }
  return Array.from(grouped,([k,v])=>(k||'来源待核实')+' · '+v.join('，')).join('\n');
}
export function noteText(row) {
  return [...new Set([row.memory?'已采用历史纠正经验':'',row.reviewReason,
    ...(row.assumptions||[]),sourceSummary(row)].filter(Boolean))].join('\n');
}
export function formula(row) {
  if(row.input?.noCount || row.outputState==='不计时' || row.totalTMU==null) return '不计入工时';
  return fmt(row.unitTMU)+' TMU × '+fmt(row.quantity)+' × '+fmt(row.frequency,true)+' = '+fmt(row.totalTMU)+' TMU（'+seconds(row.estimatedSeconds)+'）';
}
