// Keep the two outputs from the same conversion. Editing and approval never re-run a provider.
import {statsMarkup,evidenceLabel} from './source-view.js';
import { stageNames } from './progress.js';
import { $, state, escape as h, openPanel } from './common.js';
import { displayCode, sourceSummary, formula, judgmentFields, confidenceLabel } from './display.js';

function snapshot(rows=[]) {
  return (rows || []).map(r=>({
    ids:r.input.segmentIds, step:r.stepId, family:r.actionFamily, code:displayCode(r),
    text:r.standardDescription, object:r.input.object, verb:r.input.verb,
    relation:r.trace.relation, review:r.reviewLevel,
    link:r.trace.events.filter(e=>e.refersTo).map(e=>e.refersTo).join('、'),
    states:(r.input.aiUnits||[]).map(u=>[u.startState,u.endState].filter(Boolean).join(' → ')).filter(Boolean),
    assumptions:r.input.assumptions||[], reason:r.judgment?.reason
  }));
}

export function recordAnalysis(result, fallback) {
  if(fallback) {
    const previous=state.analysis;
    state.analysis={...previous, fallback:true, diagnostics:{...previous.diagnostics,input:result.diagnostics?.input}, local:snapshot(result.rows), localMs:result.diagnostics?.elapsedMs};
    return;
  }
  const d=result.diagnostics;
  // Importing a worksheet and re-encoding are not new model requests.
  state.analysis=d && {
    diagnostics:d, fallback:false, usage:result.usage,
    ai:['ai','hybrid','embedded'].includes(d.mode)&&(d.callCount||d.cached)?snapshot(result.aiComparison):[],
    local:['ai','hybrid','embedded'].includes(d.mode)?snapshot(result.localComparison||result.rows):[],
  };
}

// Never persist raw request diagnostics, provider errors or the retrieved rule/profile context.
export function savedAnalysis() {
  const a=state.analysis;
  if(!a) return null;
  const d=a.diagnostics;
  const {mode,status,success,model,protocol,elapsedMs,inputMode,callCount,reviewCount,profile,cached,fallback}=d;
  return {...a, restored:true, diagnostics:{input:d.input,mode,status,success,model,protocol,elapsedMs,inputMode,callCount,reviewCount,profile,cached,fallback,failedIds:d.failedIds,partialFallback:d.partialFallback,batches:[]}};
}

const duration=ms=>Number.isFinite(ms)?(ms<1000?Math.round(ms)+' ms':(ms/1000).toFixed(2)+' 秒'):'未记录';
const isFailure=d=>['ai','hybrid','embedded'].includes(d.mode) && (!d.success || !!d.failedIds?.length || !!d.status?.includes('AI 分析部分成功') || d.status==='部分语义待复核');
export function renderAnalysis(stale) {
  const a=state.analysis, d=a?.diagnostics;
  const status=$('analysis-status'), details=$('analysis-details'), fallback=$('fallback');
  const hasAI=['ai','hybrid','embedded'].includes(d?.mode);
  const failure=d && isFailure(d) && !a.fallback;
  status.hidden=details.hidden=!d;
  fallback.hidden=!failure || stale || !!d.fallback;
  if(!d) return;
  $('review-bar').hidden=false;
  status.textContent=d.mode==='embedded'&&d.fallback?'快速转换 · 未采纳 AI':d.mode==='embedded'&&!d.callCount&&!d.cached?'快速转换 · 未调用模型':a.fallback?'已用本地转换':d.cached?'已复用转换结果':d.mode==='embedded'?failure?'本地 AI · 待核实':'本地 AI · 规则已核对':failure?'外部 AI · 待核实':d.callCount?'外部 AI':d.mode==='recode'?'已重新编码':'本地转换';
  status.dataset.warn=String(a.fallback || failure);
  status.title=[d.model,d.protocol,duration(d.elapsedMs)].filter(Boolean).join(' · ');
  details.textContent=hasAI?'分析详情与对比':'分析详情';
  details.onclick=()=>showAnalysis(stale);
  if(failure && !state.rows.length && !state.excluded.length && !d.input?.reason) {
    $('empty').querySelector('strong').textContent='未生成可用的 AI 结果。可查看分析详情，或用原输入重新分析。';
  }
}

const json=value=>'<pre tabindex="0">'+h(JSON.stringify(value,null,2))+'</pre>';
const summary=items=>'<dl>'+items.filter(([,v])=>v!=='' && v!=null).map(([k,v])=>
  '<dt>'+h(k)+'</dt><dd>'+h(v)+'</dd>').join('')+'</dl>';

function proposalFields(p) {
  if(!p) return [];
  const rec=p.recommendedCandidate;
  if(!rec) return [['动作特征',p.semanticAnalysis?.physicalBehavior],['拆合依据',p.actionRelationship?.reason]];
  const code=[rec.suggestedCode,rec.condition,rec.reason].filter(Boolean).join(' · ');
  const match=p.vocabularyMatch;
  return [
    ['动作特征',p.semanticAnalysis.physicalBehavior],['拆合依据',p.actionRelationship.reason],
    ['词汇匹配',[match.matched?'命中':'未命中',match.method].filter(Boolean).join(' · ')],
    ['模型首选',[rec.family,code].filter(Boolean).join(' · ')],['模型置信度',confidenceLabel(rec)],
    ['备选及条件',p.alternativeCandidates.map(o=>[o.suggestedCode||o.family,o.kind,o.condition,o.reason].filter(Boolean).join(' · ')).join('\n')],
    ['建议默认值',p.parameters.defaulted.map(x=>x.name+' '+x.value+(x.basis?'（'+x.basis+'）':'')).join('、')]
  ];
}

export function modelDetails(units) {
  if(!units?.length) return '';
  return units.map(u=>`<div class="model-unit">
    <b>${h(u.segmentId)} · ${h([u.family||'类别未定',u.kind,u.relation,u.completion].filter(Boolean).join(' · '))}</b>
    <p>${h(u.standard || u.quote)}</p>
    ${summary([
      ['原文证据',u.quote],['对齐前动作',u.modelVerb],['操作与目的',[u.actor,u.hand,u.verb,u.object,u.goal].filter(Boolean).join(' · ')],
      ['物理行为',[...new Set([u.motion?.effect,...(u.motion?.changes||[]),u.motion?.phase,u.motion?.result].filter(Boolean))].join(' · ')],
      ['方向与数量',[u.motion?.direction,u.motion?.quantity].filter(Boolean).join(' · ')],
      ['控制状态',[u.motion?.controlBefore,u.motion?.controlAfter].filter(v=>v && v!=='不明').join(' → ')],
      ['所指对象',[u.motion?.reference,u.motion?.antecedentId,u.motion?.linkBasis].filter(Boolean).join(' · ')],
      ['类别区别',u.motion?.comparison],['不确定影响',[u.motion?.uncertainty,u.motion?.impact].filter(Boolean).join(' · ')],
      ['复核状态',[u.revised?'已采用局部修正':'',...(u.reviewFlags||[])].filter(Boolean).join(' · ')],
      ['前后状态',[u.startState,u.endState].filter(Boolean).join(' → ')],['模型识别',u.known],
      ['推断',u.inferred],['缺失',u.missing],
      ...(u.proposal?proposalFields(u.proposal):[['备选及条件',[u.alternative,u.condition].filter(Boolean).join(' · ')]]),
      ['建议规则',u.rules],['不确定性',u.uncertainty]
    ])}
  </div>`).join('');
}

function objectSummary(r){
  const prev=r.context?.before, next=r.context?.after;
  const describe=x=>x && [x.names.join(' / '), x.hands.join('、') || (x.released?'已释放':'控制未明'),x.phase,
    x.location && '位置 '+x.location,x.installed?'已装入工装':'',x.interrupted?'独立操作中断':'',
    x.pending?'待接续':'',x.uncertain?'待核实':''].filter(Boolean).join(' · ');
  const id=r.input.objectId;
  return [
    ['对象关联',[id,r.input.linkBasis].filter(Boolean).join(' · ')],
    ['操作前',describe(prev?.objects?.[id])],['操作后',describe(next?.objects?.[id])],
    ['状态依据',next?.objects?.[id]?.basis],['保留疑问',next?.uncertainty?.join('、')]
  ];
}

function currentRows() {
  return state.rows.map((r,i)=>{
    const s=r.input;
    const human=[...(s.manualFields||[]),({split:'拆分',merge:'合并'})[s.boundary],s.choice].filter(Boolean);
    return `<details ${i===state.selected?'open':''}>
      <summary>第 ${h(r.stepId || i+1)} 步 · ${h(r.actionFamily || '类别未定')} · ${h(displayCode(r))} · ${h(r.reviewLevel)}</summary>
      <p>${h(r.standardDescription)}</p>
      ${summary([
        ['原文',r.sourceText],['证据关联',r.trace.relation],
        ['命中词条',r.bpsHits?.filter(x=>x.primary).map(h=>h.word+' · '+h.source).join(' / ')],
        ['未覆盖原文',s.segmentIds.flatMap(id=>state.unmatchedSpans?.[id]||[]).map(p=>p.word+' ['+p.start+', '+p.end+')').join(' / ')],
        ['人工纠正',r.memory?.reason],['人工修改',human.map(k=>({standardDescription:'标准句',actionFamily:'类别',quantity:'数量',frequency:'频率',hand:'手别'})[k]||k).join('、')],
        ['分层核对',Object.entries(r.audit.checks||{}).map(([k,v])=>k+' · '+v).join(' / ')],['审核归因',r.judgment?.attribution],['模型类别',r.judgment?.modelFamilies?.filter(Boolean).join(' / ')],
        ...objectSummary(r),['描述类型',s.inputMode],...judgmentFields(r.judgment),
        ['参数来源',sourceSummary(r)],['假设',[...new Set([...(s.assumptions||[]),...r.assumptions])].join('、')],
        ['规则命中',r.ruleIds.join(' / ')],['规则输出',r.finalCode?'正式 '+r.finalCode:r.candidateCode?'候选 '+r.candidateCode:'无计时代码'],
        ['候选条件',r.alternatives.map(o=>[o.code||o.family,o.condition,o.reason].filter(Boolean).join(' · ')).join('\n')],
        ['处理原因',[...new Set([r.reviewReason,...r.audit.issues.map(x=>x.message)].filter(Boolean))].join('；')],
        ['工时',formula(r)]
      ])}
      ${s.contextUnits?.length?'<details><summary>不计时的控制记录</summary>'+modelDetails(s.contextUnits)+'</details>':''}
      ${s.trailingUnits?.length?'<details><summary>工序结束时的控制记录</summary>'+modelDetails(s.trailingUnits)+'</details>':''}
      ${s.aiUnits?.length?'<details><summary>采用的 AI 建议与证据</summary>'+modelDetails(s.aiUnits)+'</details>':''}
      ${r.context?'<details><summary>工序上下文 · 动作前后</summary>'+json(r.context)+'</details>':''}
    </details>`;
  }).join('');
}

const labels={controlBefore:'操作前控制',controlAfter:'操作后控制',alternative:'备选类别',actionFamily:'类别',family:'类别',hand:'手别',verb:'动作',object:'对象',origin:'来源',target:'目标',tool:'工具',quantity:'数量',
  frequency:'频率',repeatRole:'重复关系',direction:'方向',actor:'执行者',effect:'状态变化',relation:'动作关系',completion:'执行状态',
  carriedObject:'随行物料',repetition:'重复次数',reference:'指代',quote:'证据',goal:'目的',standard:'规范描述',parameters:'编码参数',code:'编码',boundary:'拆合',event:'事件'};
const patchNames={add_event:'补充事件',replace_field:'修改字段',remove_unsupported_fact:'移除无依据的事实',
  update_relation:'修正关系',resolve_reference:'解析指代'};

function retrievalInfo(b){
  const info=b.retrieval;
  if(!info) return '';
  return summary([['专业边界',(info.boundaries||[]).join('、')||'无匹配'],['进入模型请求',info.sent?'是':'否'],['IE 审核案例',info.caseStatus]]);
}
function reviewDetails(b) {
  const v=b.review;
  if(!v) return '';
  const issues=Object.entries(v.issues||{}).map(([id,list])=>id+' · '+list.join('、')).join('\n');
  const patches=(v.patchAudit||[]).map(item=>{
    const target=v.targets?.[item.target];
    return `<li><b>${h([item.segmentId,item.target,patchNames[item.op]||item.op,labels[item.field]||item.field].filter(Boolean).join(' · '))}</b>
      <span class="review-verdict" data-tone="${item.accepted?'accepted':'warning'}">${item.accepted?'已采用':'未采用'}</span>
      <p>${h([target?.issue,item.quote && '原文「'+item.quote+'」',item.reason].filter(Boolean).join(' · '))}</p></li>`;
  }).join('');
  return `<details open><summary>二次语义复核 · ${h(duration(v.elapsedMs))}</summary>
    ${summary([['审核问题',issues],['有修正的片段',v.acceptedIds?.join('、')||'无，保留首轮待审'],['复核错误',v.error]])}
    ${retrievalInfo(v)}
    ${patches?'<h3>逐项修正记录</h3><ol class="patch-list">'+patches+'</ol>':''}
    ${v.targets?'<details><summary>复核目标与证据</summary>'+json(v.targets)+'</details>':''}
    <details><summary>首轮建议</summary>${modelDetails(b.firstOutput?.filter(u=>v.ids.includes(u.segmentId)))}</details>
    <details><summary>修正后提交审核的动作</summary>${modelDetails(v.output)||'没有通过校验的局部修正'}</details>
    <details><summary>复核请求与实际响应</summary>${json({request:v.request,output:v.original})}</details>
  </details>`;
}

function requestDetails(a) {
  const batches=a.diagnostics.batches || [];
  if(a.restored) return '<p>此工作区从浏览器恢复。出于隐私考虑，批次详情仅在分析时所在的标签页保留。可在各行查看已保留的模型建议。</p>';
  return batches.map((b,i)=>`<details ${i===0||!b.success?'open':''}>
    <summary>第 ${i+1} 批 · ${b.reused?'复用已核验响应 · ':''}${h(b.status || (b.success?'成功':'未完成'))} · ${h(duration(b.elapsedMs))}</summary>
    ${summary([
      ['片段',(b.ids||[]).join('、')],['设备',b.runtime?.backend],
      ['实际运行',b.runtime?.threads?b.runtime.threads+' 线程 · GPU '+b.runtime.layers+' 层':''],
      ['复用 / 重算 Token',b.runtime?.reusedTokens!=null?b.runtime.reusedTokens+' / '+(b.runtime.computedTokens??'未知'):''],
      ['Prefill / Decode',b.runtime?.prefillMs!=null&&b.runtime?.decodeMs!=null?duration(b.runtime.prefillMs)+' / '+duration(b.runtime.decodeMs):''],
      ['设备限制',b.runtime?.fallbackReason],['输入 / 输出 Token',b.runtime?.tokens?b.runtime.tokens.prompt_tokens+' / '+b.runtime.tokens.completion_tokens:''],['纯推理',b.runtime?.ms?duration(b.runtime.ms):''],['分组依据',b.windowReason],['复核依据',b.reviewReason],['模型',b.model],['结构校验',b.success?'有可解析项':'未通过'],
      ['参考案例',(b.examples?.length||0)+' 条'],['已确认参数',(b.profiles?.length||0)+' 项'],
      ['错误',b.error],['处理说明',(b.notes||[]).join('\n')]
    ])}
    ${retrievalInfo(b)}
    ${reviewDetails(b)}
    ${b.firstOutput?.length?'<details><summary>首轮识别的动作、目的与指代</summary>'+modelDetails(b.firstOutput)+'</details>':''}
    ${b.rules?.length?`<details><summary>检索到的规则 · ${b.rules.length} 条</summary>
      ${b.rules.map(r=>`<p><b>${h(r.id)}</b>　${h(r.text)}</p>`).join('')}</details>`:''}
    ${b.request?`<details><summary>实际提示词与结构化输出约束</summary>
      <pre tabindex="0">${h(b.request.system)}</pre>
      <details><summary>${b.runtime?'本地输入摘要':'发送的工序数据和知识'}</summary>${json(b.request.data)}</details>
      <details><summary>输出格式</summary>${json(b.request.outputFormat)}</details></details>`:''}
    ${b.context?'<details><summary>工序状态快照与已确认条件</summary>'+json({context:b.context,profiles:b.profiles,examples:b.examples})+'</details>':''}
    ${b.delta!=null?'<details><summary>模型实际返回 · 物理变化与补充字段</summary><pre>'+h(b.delta)+'</pre></details>':''}
    ${b.request?.recovered?'<details><summary>按原文恢复的字段</summary>'+json(b.request.recovered)+'</details>':''}
    ${b.original?'<details><summary>'+(b.delta!=null?'合并原文后的事件':'首轮原始输出 · JSON')+'</summary>'+json(b.original)+'</details>':''}
  </details>`).join('') || '<p>未记录模型请求。</p>';
}

// Align by connected source spans. Splits and merges stay in one cell and are not timed twice.
function comparison(a) {
  if(a.diagnostics.callCount===0&&!a.diagnostics.cached) return '<p>'+h(a.diagnostics.status)+'。本次没有可比较的模型输出。</p>';
  const raw=(a.diagnostics.batches||[]).flatMap(b=>b.output||[]);
  const semanticOnly=!a.ai.length&&raw.length;
  const indexes=new Map(state.segments.map((s,i)=>[s.id,i]));
  const ends=state.segments.map((_,i)=>i);
  for(const r of [...a.local,...a.ai]) {
    const first=indexes.get(r.ids[0]), last=indexes.get(r.ids.at(-1));
    if(first!=null && last!=null) ends[first]=Math.max(ends[first],last);
  }
  const groups=[], byId=new Map();
  for(let i=0;i<ends.length;){
    const group={sources:[],local:[],ai:[]};
    for(let end=ends[i];i<=end;i++){
      end=Math.max(end,ends[i]);
      const s=state.segments[i];
      group.sources.push(s);
      byId.set(s.id,group);
    }
    groups.push(group);
  }
  for(const mode of ['local','ai']) for(const r of a[mode]) byId.get(r.ids[0])?.[mode].push(r);
  if(semanticOnly) for(const u of raw) byId.get(u.segmentId)?.ai.push({
    step:u.segmentId,text:u.quote,verb:u.verb,object:u.object,relation:u.relation,
    reason:[u.hand,u.tool,u.target,u.motion?.effect].filter(Boolean).join(' · '),states:[],assumptions:[],
  });
  const cell=rows=>rows.map(r=>`<section>
    <b>${h([r.step,r.family,r.code,r.review].filter(Boolean).join(' · '))}</b>
    <p>${h(r.text)}</p>
    ${r.reason?'<p>'+h(r.reason)+'</p>':''}
    <div>${h([r.verb,r.object,r.relation,r.link,...r.states,...r.assumptions].filter(Boolean).join(' · '))}</div>
  </section>`).join('') || '<span>无独立计码行</span>';
  return `<p class="hint">按原始片段对齐，保留分析时的拆合、上下文和候选。后续人工修改见当前结果。</p>
    ${groups.map(g=>`<div class="comparison-group">
      <div class="quote">${h(g.sources.map(s=>s.id+'　'+s.text).join('\n'))}</div>
      <div class="compare-grid">${['local','ai'].map(key=>`<div>
        <h3>${key==='ai'?(semanticOnly?'模型事件（编码前）':'模型方案经本地审核'):'纯本地'} · ${g[key].length} 行</h3>${cell(g[key])}
      </div>`).join('')}</div>
    </div>`).join('')}`;
}

function eventEvidence(e){
  const a=e.actionEvidence;
  const span=a?[a.start,a.end]:e.evidenceSpan;
  const annotated=k=>e[k]?[e[k],e.provenance?.[k]&&e.provenance[k]!=='原文明确描述'?'（'+e.provenance[k]+'）':''].join(''):'';
  return `<div class="hub-evidence"><strong>${h(evidenceLabel(e))}</strong>
    ${summary([
      ['动作与目的',[e.originalVerb,e.purpose,e.executionStatus].filter(Boolean).join(' · ')],
      ['手别 / 对象',['hand','object'].map(annotated).filter(Boolean).join(' · ')],
      ['物理变化',displayValue(e.physicalChanges)],['位置变化',[e.sourceLocation,e.targetLocation].filter(Boolean).join(' → ')],
      ['工具',[annotated('tool'),annotated('toolObjectId')].filter(Boolean).join(' · ')],['结构',e.rolePattern],['依据',e.linkBasis],['待核实',e.unresolvedFields?.join('、')]
    ])}
    ${e.contextEvidence?.length?'<details><summary>上下文事实证据</summary>'+json(e.contextEvidence)+'</details>':''}
    <details><summary>事件字段与来源</summary>${json(e)}</details>
  </div>`;
}

function roleDetails(){
  const show=state.rows.map(r=>{
    const unit=r.codingUnit;
    return `<details class="model-unit" ${r===state.rows[state.selected]?'open':''}><summary>${h(r.stepId)}　${h(r.standardDescription)} · ${h(unit?.status)}</summary>
    ${summary([['工业词形',[...new Set((r.wordMatches||[]).map(w=>w.text+' → '+w.name+(w.requiresReview?'（待核实）':'')))].join('、')],['拆合依据',unit?.basis],['适用规则',r.ruleVersion+' · '+r.ruleIds.join(' / ')],['主码',r.code||'无'],['参数和来源',Object.entries(r.parameterSources).map(([k,v])=>k+' '+(r.parameters[k]??(k==='数量'?r.quantity:k==='频率'?r.frequency:'—'))+' · '+v).join('，')]])}
    ${(r.industrial||[]).map(eventEvidence).join('')}
    ${unit?'<details><summary>计码单元与来源事件</summary>'+json(unit)+'</details>':''}
    </details>`;
  }).join('');
  const unlinked=state.unlinked||[];
  const warning=unlinked.length?'<details class="review-message caution" open><summary>'+unlinked.length+' 项原文事件未关联计码行，请核实是否遗漏或已附带</summary>'+unlinked.map(e=>'<p>'+h(evidenceLabel(e)+' · '+(e.originalVerb||'动作未定'))+'</p>').join('')+'</details>':'';
  return warning+'<p>以下为原文角色假设。证据区间按字符计，含起点、不含终点。当前计码结论见各行。</p>'+show+state.excluded.map(e=>`<p>${h(evidenceLabel(e))} · 不计入 · ${h(e.reason||e.completion)}</p>`).join('');
}
function fusionDetails(d){
  if(!d.fusion)return '<p>'+h(d.callCount?'会话未保存模型原始响应，重新分析可查看。':d.status)+'</p>';
  const group=(x=[])=>x.map(k=>labels[k]||k).join('、');
  const content=rows=>rows.map(r=>[r.sentence,r.actionFamily,r.code||r.status].join(' · ')).join(' / ');
  return '<p>以下按计码单元核对拆分与合并。模型贡献和字段来源见“事实审核”。</p>'+d.fusion.map(f=>`<details class="model-unit" open><summary>${h(f.ids.join(' / '))}　采用${h(f.winner)} · ${h(f.reason)}</summary>${summary([['送审原因',d.routing?.[f.ids[0]]||'未发送'],['本地',content(f.local)],['AI 审核后',content(f.ai)],['通过审核',group(f.fields)],['AI 修改',group(f.changed)||'无'],['本地依据',f.localBasis.join('、')],['模型依据',f.aiBasis.join('、')]])}<details><summary>双方候选与原始语义</summary>${json({local:f.local,model:f.ai,rejected:f.rejected,supportingFacts:f.supportingFacts,events:(d.semanticActions||[]).filter(e=>f.ids.includes(e.sourceSegmentId))})}</details></details>`).join('');
}

function timeline(){
  const states=state.objectStates||{};
  const objects=state.objects||{};
  const position=ref=>{
    const value=states[ref];
    if(!value) return '';
    return [value.phase,(value.hands||[]).join('、'),value.location,value.intendedState,
      value.packaged===false?'已拆包':value.packaged===true?'带包装':'',...(value.uncertainty||[])].filter(Boolean).join(' · ');
  };
  const entries=(state.events||[]).filter(e=>Number.isInteger(e.order));
  const traces=entries.map(e=>{
    const facts=(state.analysis?.diagnostics?.supportingFacts||[]).filter(f=>f.eventId===e.eventId);
    const attach=e.standalone?(e.codingUnitIds?.join('、')||'待关联'):'不单计';
    return '<details class="model-unit"><summary>'+h([e.sourceSegmentId,e.actionEvidence?.quote||e.quote,e.relation,attach].join('　'))+'</summary>'+
      summary([['物料',[e.objectId,e.objectName].filter(Boolean).join(' · ')],['手别 / 并行组',[e.hand,e.parallelGroup].filter(Boolean).join(' · ')],
        ['模型佐证',facts.map(f=>[f.verb,f.object,f.target].filter(Boolean).join(' · ')).join(' / ')],['操作前',position(e.stateBefore)],['操作后',position(e.stateAfter)],['证据',e.evidenceStatus],['关联依据',e.controlBasis],
        ['待核实',e.unknownFields?.join('、')]])+json({event:e,before:states[e.stateBefore],after:states[e.stateAfter]})+'</details>';
  });
  return '<p>'+Object.keys(objects).length+' 个物料对象 · '+entries.length+' 个原文事件 · '+entries.filter(e=>!e.standalone).length+' 项不单计</p>'+
    '<details><summary>物料名称与编号</summary>'+summary(Object.entries(objects).map(([id,o])=>[id,o.names.join('、')]))+'</details>'+traces.join('');
}

const metrics=[
  ['newEvents','新增有效事件'],['acceptedFields','采纳有效字段'],['corrections','纠正本地语义'],
  ['references','解决指代'],['relations','补充动作关系'],['categories','采纳类别建议'],
  ['boundaries','采纳拆合建议'],['codeChanges','最终编码变化'],['rejected','冲突及未采纳字段']
];

function contributionSummary(d) {
  if(!d.contributions)return '';
  return '<h3>AI 对本次转换的贡献</h3><dl class="contributions">'+metrics.map(([k,label])=>
    '<div><dt>'+label+'</dt><dd>'+h(d.contributions[k]??'—')+'</dd></div>').join('')+
    '</dl><p class="hint">按原文直接恢复的字段单独标注。模型实际补充或更改了 '+h(d.appliedFields??0)+' 个事实字段。类别和拆合单列，冲突及未采纳含证据不足。各项不能相加作为正确率。</p>';
}

const displayValue=value=>Array.isArray(value)?value.map(displayValue).join('、'):
  value&&typeof value==='object'?JSON.stringify(value):value===true?'是':value===false?'否':String(value??'');
function fieldTable(e) {
  const rows=(e.fields||[]).map(entry=>{
    const mood=entry.status==='已采纳'?'accepted':entry.status==='已拒绝'||entry.status==='存在冲突'?'rejected':'warning';
    return `<tr><th scope="row">${h(labels[entry.field]||entry.field)}</th>
      <td>${h(displayValue(entry.original)||'—')}</td><td>${h(displayValue(entry.value)||'—')}</td>
      <td><span class="review-verdict" data-tone="${mood}">${h(entry.status)}${entry.applied?' · 已写入':''}</span><br>${h(entry.source)}</td>
      <td>${h(entry.reason||'—')}</td></tr>`;
  }).join('');
  const location=e.span?.length===2?'['+e.span.join(', ')+')':'';
  return `<div class="quote">${h(e.segmentId)}　${h(e.quote)}</div>
    ${summary([['事件编号',e.eventId],['证据位置',location&&location+'　按字符计，含起点、不含终点'],['物理变化',displayValue(e.effects)]])}
    ${rows?`<div class="audit-scroll" tabindex="0" role="region" aria-label="向右滚动查看字段审核依据">
      <table class="audit-table" aria-label="逐字段审核"><thead><tr>${['字段','原始建议','审核结果','状态与来源','判定依据'].map(label=>'<th scope="col">'+label+'</th>').join('')}</tr></thead>
      <tbody>${rows}</tbody></table></div>`:'<p>暂无字段审核记录。</p>'}
    ${e.contextEvidence && Object.keys(e.contextEvidence).length?'<details><summary>上下文事实证据</summary>'+json(e.contextEvidence)+'</details>':''}
    <details><summary>此事件的完整审核记录</summary>${json(e)}</details>`;
}

function auditView(a){
  const d=a.diagnostics;
  if(a.restored)return '<p>为保护生产信息，浏览器未保存逐字段诊断。请重新分析或打开已导出的完整诊断 JSON。</p>';
  const misses=d.omissions||[];
  const missing=misses.length?`<details class="omission-list"><summary>遗漏核查记录 · ${misses.length} 项</summary>
    ${misses.map(x=>`<section><b>${h([x.segmentId,x.verb,x.issue].filter(Boolean).join(' · '))}</b>
      ${summary([['原文',x.quote],['可能影响',x.impact],['待补信息',x.needed]])}</section>`).join('')}</details>`:'';
  const events=d.fieldAudit||[];
  return contributionSummary(d)+missing+(!events.length?
    '<p>'+h(d.callCount?'没有可用的字段审核记录，请查看模型请求。':d.status)+'</p>':
    `<label class="field event-select">查看事件（共 ${events.length} 项）
       <select id="audit-event">${events.map((e,i)=>`<option value="${i}">${h([e.segmentId,e.verb,e.quote].filter(Boolean).join(' · '))}</option>`).join('')}</select>
     </label><section id="audit-fields"></section>`);
}
function bindAudit(d) {
  const picker=$('audit-event');
  if(!picker)return;
  const ids=state.rows[state.selected]?.input.segmentIds||[];
  picker.selectedIndex=Math.max(0,d.fieldAudit.findIndex(e=>ids.includes(e.segmentId)));
  picker.onchange=()=>{$('audit-fields').innerHTML=fieldTable(d.fieldAudit[picker.selectedIndex]);};
  picker.onchange();
}

function missingAnalysis(d) {
  const failed=new Set(d.failedIds||[]);
  if(!failed.size)return '';
  const errors=new Map();
  for(const b of d.batches||[]) for(const id of b.ids||[]){
    if(!b.success)errors.set(id,b.error||b.status);
    else if(b.review?.ids?.includes(id)&&!b.review.success)errors.set(id,b.review.error||'复核未完成');
  }
  return '<details class="omission-list"><summary>模型未完整处理的原文 · '+failed.size+' 段</summary>'+
    state.segments.filter(s=>failed.has(s.id)).map(s=>'<p><b>'+h(s.id)+'</b>　'+h(s.text)+'<br>'+
      h(errors.get(s.id)||'未取得完整的模型证据，请核对本地候选。')+'</p>').join('')+'</details>';
}

function routes(d) {
  const entries=Object.entries(d.routeDetails||{});
  if(!entries.length)return '';
  const inferred=new Set(d.inferredIds||[]),saved=new Set(d.reusedIds||[]);
  const names=['','规则','已审案例','内置模型'];
  const details=entries.map(([id,{level,reason}])=>[
    id+' · '+names[level],reason+(level!==3?'':saved.has(id)?' · 复用已审片段':
      inferred.has(id)?' · 已推理':' · 无执行回执')]);
  const label=d.cached?'上次分流 · 本次整表复用':
    '分流依据 · 规则 '+d.localIds.length+' / 案例 '+d.learnedIds.length+' / 模型 '+d.modelIds.length;
  return '<details><summary>'+h(label)+'</summary>'+summary(details)+'</details>';
}

function showAnalysis(stale) {
  const a=state.analysis, d=a.diagnostics, hasAI=['ai','hybrid','embedded'].includes(d.mode);
  const tabs=[['current','当前结果'],['roles','语义与证据'],['timeline','物料状态'],...(hasAI?[['audit','事实审核'],['fusion','候选融合'],['compare','本地与 AI 对比'],['requests','模型请求']]:[])];
  const status=d.cached?'本次从缓存读取，以下请求与原始建议来自上次分析':a.fallback?'已手动回退至本地分析':d.fallback?d.status+' · 已降级到本地':d.status;
  openPanel('分析详情',`<div class="tabs" role="group" aria-label="查看内容">${tabs.map(([key,label])=>
    `<button data-analysis-tab="${key}" aria-pressed="false">${label}</button>`).join('')}</div>
    <div class="trace">
      ${stale?'<p class="review-message caution">当前输入已变更，以下为上次转换结果。</p>':''}
      ${statsMarkup(d.input)}
      ${state.sourceMap?'<button type="button" id="inspect-source" class="link">查看断句与原文定位</button>':''}
      ${missingAnalysis(d)}
      ${routes(d)}
      <details class="run-details"><summary>${h([status,d.model,hasAI&&d.callCount!=null?'请求 '+d.callCount+' 次':'',duration(d.elapsedMs)].filter(Boolean).join(' · '))}</summary>
      ${summary([
        ['分析模式',a.fallback?'本地分析（手动回退）':d.mode==='embedded'?'本地 AI':d.mode==='hybrid'?'外部 AI · 按需':hasAI?'外部 AI · 全量':'快速转换'],['运行状态',status],['转换引擎耗时',duration(d.elapsedMs)],['复用已校验窗口',d.reusedCount||''],
        ['描述类型',d.inputMode || state.lastInput?.inputMode],['模型 / 协议',[d.model,d.protocol].filter(Boolean).join(' · ')],
        ['模型请求',hasAI?(d.callCount==null?'未记录':d.callCount+' 次，含 '+d.reviewCount+' 次局部复核'):'未调用'],
        ['语义结构',({compact:'精简',full:'完整'})[d.profile]],['本地回退',a.fallback?'已手动回退 · '+duration(a.localMs):hasAI&&!d.success?'模型失败，仅保留本地待审结果':d.failedIds?.length?'模型未完成的片段保留可用证据，按本地规则审核':d.fusion?.some(g=>g.review&&g.winner==='本地')?'部分分歧采用本地候选，详见候选融合':'未回退'],
        ['Token 用量',Object.entries(a.usage||{}).map(([k,v])=>k+' '+v).join(' · ')]
      ])}
      </details>
      ${d.timings?'<details><summary>阶段耗时 · 毫秒</summary>'+summary(Object.entries(stageNames).map(([key,label])=>[label,d.timings[key]??'—']))+'<p>模型用时含等待响应。部分阶段重叠，不能直接相加。横线表示未单独计时。</p></details>':''}
      <div id="analysis-view"></div>
    </div>`,'diagnostics');
  if($('inspect-source'))$('inspect-source').onclick=()=>$('source-detail').click();
  const buttons=[...document.querySelectorAll('[data-analysis-tab]')];
  function select(key) {
    for(const b of buttons) b.setAttribute('aria-pressed',String(b.dataset.analysisTab===key));
    $('analysis-view').innerHTML=key==='timeline'?timeline():key==='roles'?roleDetails():key==='fusion'?fusionDetails(d):key==='compare'?comparison(a):key==='requests'?requestDetails(a):
      key==='audit'?auditView(a):currentRows() || '<p>没有可独立计码的动作。</p>';
    if(key==='audit')bindAudit(d);
    $('dialog-content').scrollTop=0;
  }
  for(const b of buttons) b.onclick=()=>select(b.dataset.analysisTab);
  select(hasAI&&!a.fallback&&!a.restored&&(d.callCount||!d.success)?
    d.success&&d.contributions?'audit':'requests':'current');
}
