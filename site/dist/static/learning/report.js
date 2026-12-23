// All accuracy denominators come from labels. Never compare a correction with
// its own answer to score the first attempt or an independent holdout.
export function totals(items) {
  const counts={cases:0,active:0,candidate:0,quarantine:0,disabled:0};
  for(const k of items){
    if(k.kind==='case' && !k.imported && k.status!=='quarantine') counts.cases++;
    if(k.status==='active' && k.kind==='case')continue;
    if(Object.hasOwn(counts,k.status))counts[k.status]++;
  }
  return counts;
}
const metric=()=>({hit:0,total:0});
const measured=['sequence','standard','semantics','boundary'];
const usable=j=>j && ['verified','reference','unmatched'].includes(j.validation);
const errorGrade=j=>j && ['错误','部分正确'].includes(j.verdict);
const add=(m,ok)=>{
  if(typeof ok==='boolean'){
    m.total++;
    if(ok)m.hit++;
  }
};
export const round=ms=>Math.round(ms*100)/100;
export function compareResults(entries, runId) {
  const before=metric(), after=metric();
  let excluded=0,elapsedMs=0,callCount=0;
  const families=new Set();
  for(const e of entries){
    const pair=e.evaluations?.find(x=>x.runId===runId);
    const trial=e.trials?.find(x=>x.runId===runId);
    for(const t of [trial?.off,trial?.on]){
      elapsedMs+=t?.elapsedMs||0;callCount+=t?.callCount||0;
    }
    // One independent observation per family, even for a batch with aliases.
    if(!pair || pair.excluded || ![pair.off,pair.on].every(j=>usable(j) && typeof j.metrics?.sequence==='boolean')
        || families.has(e.family)){
      excluded++;continue;
    }
    families.add(e.family);
    add(before,pair.off.metrics.sequence);
    add(after,pair.on.metrics.sequence);
  }
  return {before,after,paired:before.total,excluded,elapsedMs:round(elapsedMs),callCount};
}

export function report(batch, entries, knowledge) {
  const out={
    total:entries.length,completed:0,failed:0,pending:0,missing:0,
    sequence:metric(), standard:metric(), semantics:metric(), boundary:metric(),
    coverage:metric(),unsafeFormal:0,corrected:metric(),
    errors:[],elapsedMs:0,callCount:0,learningMs:0,learningCalls:0,gradingMs:0,
    deferred:0,unassessed:0,conflicts:0,knowledge,
    evaluation:batch.purpose==='eval' && !batch.imported?batch.latestCompare||null:null
  };
  const categories=new Map(), written=new Set(),active=new Set(),fresh=new Set(),candidates=new Set();
  const units=out.units={first:metric(),coverage:metric(),corrected:metric(),whole:metric(),isolated:0,
    pending:0,errors:0,committed:0,active:0,activated:0,candidates:0,causes:[],fallback:0};
  const reasons=new Set();
  for(const e of entries){
    const p=e.firstPrediction, j=e.judgement;
    if(j?.units?.length){
      units.coverage.total+=j.units.length;
      if(j.completeLabels)add(units.whole,j.verdict==='正确');
      for(const u of j.units){
        add(units.first,u.firstCorrect);
        if(u.firstCorrect!==null)units.coverage.hit++;
        if(u.firstCorrect===false){
          units.errors++;add(units.corrected,u.correction==='已自动纠正');
        }
        if(u.quarantine)units.isolated++;
        else if(u.waiting)units.pending++;
        if(u.waiting||u.quarantine)reasons.add(u.waiting||u.quarantine);
        if(p?.error&&u.firstCorrect!==null)units.fallback++;
      }
    }else if(j?.reason)reasons.add(j.reason);
    if(e.learning?.error)reasons.add('知识未写入 · '+e.learning.error);
    if(!batch.imported){
      for(const k of e.learning?.items||[]){
        written.add(k.id);
        if(k.liveStatus==='active')active.add(k.id);
      }
      for(const k of e.learning?.receipts||[]){
        if(k.transition!=='support'&&k.status==='active')fresh.add(k.id);
        if(k.transition==='new'&&k.status==='candidate')candidates.add(k.id);
      }
    }
    if(!p) {out.pending++;continue}
    out.completed++;
    out.callCount+=p.callCount||0;
    out.elapsedMs+=p.elapsedMs||0;
    out.gradingMs+=e.gradingMs||0;
    out.learningMs+=e.learning?.elapsedMs||0;
    out.learningCalls+=e.learning?.callCount||0;
    if(e.learning?.reflection?.deferred || e.learning?.error)out.deferred++;
    if(!e.answer)out.missing++;
    if(p.error || e.error || j?.validation==='runtime')out.failed++;
    else if(!j || ['待核实','参考信息不足'].includes(j.verdict) || e.learning?.error)out.pending++;
    if(j?.validation==='quarantine')out.conflicts++;
    if(!usable(j)){
      out.unassessed++;
    } else {
      for(const key of measured)add(out[key],j.metrics[key]);
      const c=j.metrics.coverage;
      if(c && Number.isFinite(c.total) && Number.isFinite(c.hit)){
        out.coverage.total+=c.total;out.coverage.hit+=c.hit;
      }
      out.unsafeFormal+=j.metrics.unsafeFormal||0;
      if(errorGrade(j)) add(out.corrected,!!j.correctedResult?.resolved);
    }
    // Only one first cause per case. Other differences are retained for drill-down.
    const category=j?.category;
    if(!category || j.verdict==='正确')continue;
    if(!categories.has(category))categories.set(category,{category,first:0,repeat:0,corrected:0});
    const item=categories.get(category);
    if(item.first)item.repeat++;else item.first=1;
    if(usable(j) && errorGrade(j) && j.correctedResult?.resolved)item.corrected++;
  }
  units.committed=written.size;
  units.active=active.size;
  units.activated=fresh.size;
  units.candidates=[...candidates].filter(id=>!fresh.has(id)).length;
  if(!fresh.size&&!candidates.size&&!reasons.size)
    reasons.add(batch.purpose==='eval'?'独立评估不写入知识':written.size?'已存在相同知识，仅补充来源':
      !units.coverage.total?'缺少可评估的审核单元':!units.errors?'首次已匹配，未新增经验':'未获得可复用的审核证据');
  units.causes=[...reasons];
  out.errors=[...categories.values()];
  for(const key of ['elapsedMs','gradingMs','learningMs'])out[key]=round(out[key]);
  return out;
}

export function unavailable(caseId, reason){
  return {
    caseId,verdict:'待核实',validation:'runtime',reason,stage:'运行环境',category:'运行时或模型异常',
    differences:[{stage:'运行环境',category:'运行时或模型异常',field:'运行结果',reason,
      evidence:'',predicted:null,expected:null}],
    metrics:{sequence:null,standard:null,semantics:null,boundary:null,coverage:metric(),unsafeFormal:0},
    correctedResult:{rows:[],referenceCodes:[],derivedCodes:[],status:'未修正',resolved:false},
    aligned:[]
  };
}

// Learning-set scores never include a holdout or a correction as a new trial.
export function studyResults(entries){
  const result={first:metric(),corrected:metric(),whole:metric(),coverage:metric(),
    retrieved:metric(),adopted:metric(),isolated:0,waiting:0,reviewed:0,elapsedMs:0,calls:0,
    cases:0,semantics:0,suggestions:0};
  const knowledge=new Set();
  for(const e of entries){
    if(e.role!=='learn')continue;
    const p=e.firstPrediction, j=e.judgement;
    if(e.answer)result.reviewed++;
    if(p){
      add(result.retrieved,!!p.trace?.length);
      add(result.adopted,!!p.trace?.some(v=>v.used));
      if(Number.isFinite(p.elapsedMs))result.elapsedMs+=p.elapsedMs;
      if(Number.isFinite(p.callCount))result.calls+=p.callCount;
    }
    add(result.whole,j?.metrics?.formalSequence);
    for(const unit of j?.units||[]){
      add(result.coverage,typeof unit.firstCorrect==='boolean');
      add(result.first,unit.firstCorrect);
      if(unit.firstCorrect===false)add(result.corrected,unit.correction==='已自动纠正');
      if(unit.quarantine)result.isolated++;
      else if(unit.waiting)result.waiting++;
    }
    for(const item of e.learning?.items||[]){
      if(knowledge.has(item.id))continue;
      knowledge.add(item.id);
      if(item.level==='L1')result.cases++;
      if(item.level==='L2')result.semantics++;
      if(item.level==='L3')result.suggestions++;
    }
  }
  return result;
}

export const comparisonLabels={
  whole:'整题正式代码全匹配',unit:'可比单元准确率（按已标注字段）',semantic:'语义',standard:'标准动作',
  boundary:'动作拆合',object:'对象',quantity:'数量',frequency:'频率',parameters:'参数',
  code:'首选代码命中（含候选）',formal:'正式代码命中',candidate:'候选范围命中',omitted:'动作遗漏率 ↓',
  wrongBlock:'错误阻断率 ↓',coverage:'可评估整题覆盖率',codeCoverage:'可比单元输出率'
};
// The two arms can disagree even when both receive the same grade. Report
// concrete output differences separately from adoption and final improvement.
const output=p=>JSON.stringify((p?.rows||[]).map(row=>[row.finalCode||row.code||null,
  row.quantity??null,row.frequency??null,row.outputState||'']));
export function decisionChanged(before,after){
  if(!before||!after||before.error||after.error||before.fallback||after.fallback)return null;
  return output(before)!==output(after);
}
export function adoption(entries,comparison){
  const result={validation:metric(),test:metric()};
  const accepted=new Set(['validation','test'].flatMap(role=>(comparison?.[role]?.items||[])
    .filter(item=>item.change!=='excluded').map(item=>item.caseId)));
  for(const e of entries){
    const c=e.comparison;
    if(!c||!accepted.has(e.caseId)||!c.on?.trace?.some(v=>v.used))continue;
    const before=comparison.kind==='toggle'&&c.disabled?c.disabled:c.off;
    add(result[e.role],decisionChanged(before,c.on));
  }
  return result;
}
// Strict output allowlist. Never spread task records, free text, warnings,
// evidence, traces, user IDs, version strings or item arrays into an export.
const number=value=>Number.isFinite(value)?value:null;
const pick=(obj,keys)=>Object.fromEntries(keys.map(key=>[key,number(obj?.[key])]));
function aggregateSection(section){
  if(!section?.total)return null;
  const cost=['elapsedMs','calls','failures','degraded','unavailable','retrieved','adopted'];
  const result=pick(section,['total','paired','excluded','groups','comparableUnits','improved',
    'regressed','net','deltaPP','lost','regained','unsafe']);
  result.before=pick(section.before,cost);
  result.after=pick(section.after,cost);
  result.metrics={};
  for(const [key,label] of Object.entries(comparisonLabels)){
    const m=section.metrics?.[key];
    result.metrics[label]={before:pick(m?.before,['hit','total']),after:pick(m?.after,['hit','total']),
      deltaPP:number(m?.deltaPP)};
  }
  result.severe=!!section.severe;
  result.insufficientGroups=!(section.groups>=5);
  return result;
}
function aggregateComparison(pair,entries){
  return !pair?null:{kind:pair.kind==='delta'?'本次学习前后':'学习增强开关',
    validation:aggregateSection(pair.validation),test:aggregateSection(pair.test),adoptedAndChanged:adoption(entries,pair)};
}
export function anonymousReport(task,pending={}){
  return {schema:'mtm-learning-aggregate/1.12',
    purpose:['learn','split','eval'].includes(task.purpose)?task.purpose:null,
    mode:task.mode==='embedded'?'embedded':'local',
    task:pick(task,['total','completed','failed','pending','elapsedMs','learnCount','validationCount','testCount']),
    held:!!task.held,rolledBack:task.phase==='rolledBack',historicalAssessment:!!task.historicalAssessment,
    intake:pick(pending,['pending','unreviewed','invalid','learn','holdout']),
    knowledge:pick(task.knowledge,['written','active','candidate','quarantine','withdrawn']),
    outcomes:pick(task.outcomes,['corrected','eligible','conflict','missing','deferred','learned','calls']),
    learning:studyResults(task.entries),assessment:aggregateComparison(task.assessment,task.entries),
    toggle:aggregateComparison(task.toggleAssessment,task.entries)};
}
