// Only pre-answer features may enter the split. All identifiers stay on device.
const version='source-groups/1.12.1';
function rank(key){
  let value=2166136261;
  for(let i=0;i<key.length;i++)value=Math.imul(value^key.charCodeAt(i),16777619);
  return value>>>0;
}
const check=(ok,msg)=>{if(!ok)throw Error(msg)};
export function partition({questions,families,groupKeys,purpose,split}){
  const options=split||{}, seed=String(options.seed||'mtm-112'), warnings=[];
  check(['learn','split','eval'].includes(purpose),'请选择任务用途。');
  check(questions.length && questions.length===families.length && groupKeys?.length===questions.length,
    '题目来源分组不完整，尚未开始作答。');
  const ids=new Set(questions.map(q=>q.caseId));
  check(ids.size===questions.length,'题号重复，请先修正。');
  const owners=new Map(), parent=questions.map((_,i)=>i);
  const root=i=>{
    while(parent[i]!==i){parent[i]=parent[parent[i]];i=parent[i]}
    return i;
  };
  // Union, including transitive duplicates. A seed can change set membership,
  // never break a link between a paraphrase and its source.
  questions.forEach((q,i)=>{
    const scene=q.scenarioGroup?.normalize('NFKC').trim().toLowerCase();
    const keys=[families[i],...groupKeys[i],scene&&'scene:'+scene];
    for(const key of keys.filter(Boolean)){
      if(!owners.has(key))owners.set(key,i);
      else parent[root(i)]=root(owners.get(key));
    }
  });
  const components=new Map();
  questions.forEach((_,i)=>{
    const p=root(i);
    if(!components.has(p))components.set(p,[]);
    components.get(p).push(i);
  });
  const blocks=[...components.values()].map(rows=>{
    const label=rows.map(i=>questions[i].caseId).sort();
    return {rows,order:rank(JSON.stringify([seed,label])),label:JSON.stringify(label)};
  }).sort((a,b)=>a.order-b.order || (a.label<b.label?-1:1));
  const groups=[], roles=[];
  blocks.forEach(({rows},i)=>{for(const n of rows)groups[n]='G'+(i+1)});
  const put=(block,role)=>{for(const n of block.rows)roles[n]=role};
  if(purpose!=='split'){
    for(const block of blocks)put(block,purpose==='learn'?'learn':'test');
  }else if(options.kind==='manual'){
    const designated=new Map();
    for(const [role,list] of [['test',options.testIds||[]],['validation',options.validationIds||[]]]){
      check(Array.isArray(list),'请按题号指定评估范围。');
      for(const id of list){
        check(ids.has(id),'评估清单含本批不存在的题号。');
        check(!designated.has(id)||designated.get(id)===role,'同一题号不能同时用于验证与盲测。');
        designated.set(id,role);
      }
    }
    for(const block of blocks){
      const kinds=new Set(block.rows.map(i=>designated.get(questions[i].caseId)||'learn'));
      check(kinds.size===1,'同一来源或近似改写的题目不能跨组，请将以下题号分在同一组 '+block.rows.slice(0,8).map(i=>questions[i].caseId).join('、'));
      put(block,[...kinds][0]);
    }
    check(roles.includes('learn')&&roles.includes('test'),'请单独指定盲测题，并至少保留一组学习题。');
  }else{
    check(options.kind==='auto','请明确选择手动分组或自动划分。');
    const validation=Number(options.validationPercent??15),test=Number(options.testPercent??15);
    check(validation>=0 && test>0 && validation+test<100,'请保留学习和盲测范围，评估比例之和应小于 100%。');
    const targets={learn:100-test-validation,test,validation};
    const priority=['learn','test','validation'].filter(k=>targets[k]>0);
    const sizes={learn:0,test:0,validation:0};
    // Largest groups first. Reserve a group for each requested role if possible.
    for(const [i,block] of blocks.sort((a,b)=>b.rows.length-a.rows.length).entries()){
      const empty=priority.filter(k=>!sizes[k]);
      const choices=blocks.length-i<=empty.length?empty:priority;
      const deficit=r=>targets[r]*questions.length/100-sizes[r];
      const role=choices.reduce((a,b)=>deficit(a)>=deficit(b)?a:b);
      put(block,role);
      sizes[role]+=block.rows.length;
    }
    if(validation && !sizes.validation)warnings.push('独立来源组不足，未建立验证集。');
    if(!sizes.test)warnings.push('没有可保留的独立盲测组，本批仅学习，无法判断新题收益。');
    if(Math.abs(test-100*sizes.test/questions.length)>5 || Math.abs(validation-100*sizes.validation/questions.length)>5)
      warnings.push('为避免同源题泄露，实际分组比例与设定值有差异。');
  }
  return {roles,groups,seed,version,warnings};
}

const keys=['whole','unit','semantic','standard','boundary','object','quantity','frequency',
  'parameters','code','formal','candidate','omitted','wrongBlock','coverage','codeCoverage'];
const sample=()=>({hit:0,total:0});
const side=()=>({elapsedMs:0,calls:0,failures:0,degraded:0,unavailable:0,retrieved:0,adopted:0});
const rate=v=>v.total?v.hit*100/v.total:null;
const usable=v=>typeof v==='boolean';
const add=(target,value)=>{if(usable(value)){target.total++;if(value)target.hit++}};
function runtime(out,prediction){
  if(!prediction){out.unavailable++;return}
  out.elapsedMs+=prediction.elapsedMs||0;
  out.calls+=prediction.callCount||0;
  if(prediction.fallback)out.degraded++;
  else if(prediction.error)out.failures++;
  if(prediction.trace?.length)out.retrieved++;
  if(prediction.trace?.some(h=>h.used))out.adopted++;
}
function incompatible(a,b){
  if(!a||!b)return '对照预测未完成';
  if(a.fallback||b.fallback)return '包含降级运行';
  if(a.error||b.error)return '预测失败';
  if(['mode','settingsHash','ruleHash','modelVersion','analysisRevision','sourceText','caseId'].some(k=>a[k]!==b[k]))
    return '两侧输入、版本或推理配置不同';
  return '';
}
function section(pairs){
  const metrics=Object.fromEntries(keys.map(k=>[k,{before:sample(),after:sample(),deltaPP:null}]));
  const result={total:pairs.length,paired:0,excluded:0,groups:0,improved:0,regressed:0,net:0,
    deltaPP:null,warnings:[],metrics,before:side(),after:side(),lost:0,regained:0,
    comparableUnits:0,unsafe:0,severe:false,items:[]};
  const groups=new Set();
  for(const {caseId,group,off,on,before,after,excluded} of pairs){
    runtime(result.before,off);
    runtime(result.after,on);
    const invalid=excluded||incompatible(off,on);
    const item={caseId,change:'excluded',reason:invalid||'',pairedUnits:0,
      applied:(on?.trace||[]).filter(h=>h.used).map(h=>h.id||h.knowledgeId).filter(Boolean)};
    result.items.push(item);
    const left=before?.metrics?.formalSequence, right=after?.metrics?.formalSequence;
    const available=(p,v)=>Boolean(!excluded&&p&&!p.fallback&&!p.error&&usable(v));
    const x=available(off,left), y=available(on,right);
    add(metrics.coverage.before,x);add(metrics.coverage.after,y);
    if(x&&!y){result.lost++;item.coverage='lost'}
    if(!x&&y){result.regained++;item.coverage='regained'}
    if(invalid){result.excluded++;continue}
    // Restrict every paired measure to the SAME unit IDs, independent of order.
    const byId=new Map((after?.units||[]).map(u=>[u.unitId,u]));
    for(const a of before?.units||[]){
      const b=byId.get(a.unitId);
      if(!b)continue;
      if(usable(a.firstCorrect)&&usable(b.firstCorrect)){
        add(metrics.unit.before,a.firstCorrect);add(metrics.unit.after,b.firstCorrect);
        result.comparableUnits++;item.pairedUnits++;
      }
      const m=a.scores||{}, n=b.scores||{};
      for(const key of keys){
        if(!usable(m[key])||!usable(n[key]))continue;
        add(metrics[key].before,m[key]);add(metrics[key].after,n[key]);
      }
      if(m.unsafeNegative===false&&n.unsafeNegative===true)result.unsafe++;
    }
    if(!x||!y){
      item.reason=!before||!after?'尚无两侧已审核评分':item.coverage==='lost'?'丢失整题可比覆盖':
        item.pairedUnits?'仅可比较部分标注单元':'缺少可核实的正式代码标注';
      result.excluded++;
      continue;
    }
    add(metrics.whole.before,left);add(metrics.whole.after,right);
    result.paired++;groups.add(group||caseId);
    item.change=left?(right?'sameRight':'regressed'):(right?'improved':'sameWrong');
    if(item.change==='improved')result.improved++;
    if(item.change==='regressed')result.regressed++;
    item.reason=right?'':after.stage||'正式代码未完全匹配';
  }
  result.groups=groups.size;
  for(const m of Object.values(metrics)){
    if(m.before.total&&m.after.total)m.deltaPP=+(rate(m.after)-rate(m.before)).toFixed(2);
  }
  result.net=result.improved-result.regressed;
  result.deltaPP=metrics.whole.deltaPP;
  result.severe=result.unsafe>0 || (result.net<=-2 && result.deltaPP<=-10);
  if(result.total){
    if(!result.paired)result.warnings.push('没有可比的整题正式代码，无法判断整题改善。');
    else if(result.groups<5)result.warnings.push('独立可比组少于 5 组，证据不足，结果仅供诊断。');
    if(result.excluded)result.warnings.push(result.excluded+' 题未纳入整题对照，保留可核对的局部标注。');
    if(result.lost)result.warnings.push(result.lost+' 题丢失可比覆盖。');
    if(result.unsafe)result.warnings.push('增强后新增明确未执行动作的错误计码。');
  }
  return result;
}
export function assess(pairs,kind){
  check(['delta','toggle'].includes(kind),'未知评估目的。');
  const validation=section(pairs.filter(p=>p.role==='validation'));
  const test=section(pairs.filter(p=>p.role==='test'));
  return {kind,validation,test,severe:validation.severe||test.severe,
    policy:'同一分区净退步至少 2 题且正式全匹配率下降至少 10 个百分点，或新增明确未执行误计'};
}
export {version as groupVersion};
