// The worker owns the original ZEN decision. The grid projects one changed
// action at a time against the very same validated card, without a round-trip.
import {state} from './common.js';
import {recall} from './corrections.js';

const own=(o,k)=>Object.hasOwn(o,k);
const unique=a=>[...new Set(a.filter(Boolean))];
const valid=n=>typeof n==='number'&&Number.isFinite(n)&&n>0;
const name=k=>({quantity:'数量',frequency:'频率',B类型:'类型'})[k]||k;
const codeOf=c=>typeof c==='string'?c:c?.code;
const blank={hand:'',actor:'',verb:'',object:'',origin:'',target:'',tool:'',station:'',timestamp:'',groupId:'',stepId:'',
  segmentIds:[],fragments:[],ruleHints:[],assumptions:[],observations:[],aiUnits:[],evidenceUnits:[],suggestions:[],
  parameters:{},quantity:null,frequency:null,manualFields:[],historyFields:[],linkedFields:[],parallelGroup:'',confirmation:''};
let card;
function config(){
  const c=state.config;
  if(card?.source===c)return card;
  const allowed=new Set(c.rules.编码.允许清单.filter(x=>own(c.tmu,x)));
  const rows=c.rules.编码.条件表;
  const byCode=new Map(),families=new Map(),profiles=new Map();
  for(const r of rows){
    if(!families.has(r.类别))families.set(r.类别,[]);
    families.get(r.类别).push(r);
    for(const d of r.需距离后缀?[1,2,3]:['']){
      const code=r.基础码+d;
      if(!allowed.has(code))continue;
      if(!byCode.has(code))byCode.set(code,[]);
      byCode.get(code).push({...r.条件,...(d?{距离档:d}:{})});
    }
  }
  for(const p of c.profiles||[]){
    const key=p.scope+'\0'+p.name;
    if(!profiles.has(key))profiles.set(key,[]);
    profiles.get(key).push(p);
  }
  return card={source:c,allowed,byCode,families,profiles,fallback:allowed.has(c.fallback)?c.fallback:[...allowed][0]};
}
function tied(code){
  const conditions=config().byCode.get(code)||[];
  return Object.fromEntries(Object.entries(conditions[0]||{}).filter(([k,v])=>conditions.every(o=>o[k]===v)));
}
function choices(family,p){
  const c=config();
  return unique((c.families.get(family)||[]).filter(r=>Object.entries(r.条件).every(([k,v])=>p[k]===v))
    .map(r=>r.基础码+(r.需距离后缀?p.距离档:'')).filter(x=>c.allowed.has(x)));
}
function resolve(a,row,family,history,manual,linked,issues){
  const {source:c,profiles,families}=config(), d=c.defaults;
  const params={},origins={},values={},priority={};
  function put(k,v,rank,label){
    k=name(k);
    if(v==null||v===''||rank<=(priority[k]||0))return;
    values[k]=v;origins[k]=label;priority[k]=rank;
  }
  for(const [k,v] of Object.entries({...a.parameters,quantity:a.quantity,frequency:a.frequency})){
    const src=row.parameterSources?.[name(k)]||'';
    if(manual.has(k)||manual.has(name(k)))put(k,v,10,'人工修改');
    else if(linked.has(k))put(k,v,9,history.has('mtmCode')?'历史知识':'人工修改');
    else if(history.has(k)||history.has(name(k)))put(k,v,row.exactEdits?.includes(k)?9:4,'历史知识');
    else if(/推测|假设|上下文|推断/.test(src))put(k,v,3,'上下文推测');
    else if(!/默认|配置|已确认|历史/.test(src))put(k,v,8,'原文明示');
  }
  for(const [scope,keys,rank] of [['工站',[a.station],7],['物料',[a.object,row.material],6],
      ['设备',[a.tool,a.origin,a.target,row.equipment,...(['B','H','Z'].includes(family)?[a.object]:[])],5]]){
    for(const key of unique(keys))for(const p of profiles.get(scope+'\0'+key)||[]){
      if(p.field==='B类型'&&family!=='B')continue;
      put(p.field,p.value,rank,scope+'配置');
    }
  }
  // Preserve worker-derived context (e.g. known mass of the same object).
  if(!row.projected)for(const [k,v] of Object.entries({...row.parameters,数量:row.quantity,频率:row.frequency})){
    const src=row.parameterSources?.[k]||'';
    if(/默认|分档|上调/.test(src)||!src)continue;
    if(src.startsWith('原文'))put(k,v,8,'原文明示');
    else if(src.startsWith('已确认'))put(k,v,5,src.slice(3,5)+'配置');
    else put(k,v,3,'上下文推测');
  }
  function field(k,fallback,allowed){
    const good=values[k]!=null&&(!allowed||allowed.includes(values[k]));
    if(!good){
      if(values[k]!=null)issues.push(k+'需核对');
      origins[k]='默认参数';
    }
    params[k]=good?values[k]:fallback;
  }
  function band(key,measure,ranges){
    if(priority[measure] && !linked.has(key) && priority[measure]>=(priority[key]||0)){
      const v=values[measure], grade=ranges.find(([,hi])=>Number.isFinite(v)&&v>=0&&v<=hi)?.[2];
      params[measure]=v;
      if(grade!=null){
        if(values[key]!=null&&values[key]!==grade&&priority[key]===priority[measure])issues.push(measure+'与'+key+'不一致');
        params[key]=grade;origins[key]=origins[measure];return;
      }
      issues.push(measure+'超出工序卡范围');
    }
    field(key,d[key],ranges.map(x=>x[2]));
  }
  if(family==='A'){
    band('重量档','重量kg',c.rules.参数.重量公斤);
    if(values.难搬===true&&!linked.has('重量档')){
      params.难搬=true;
      if(params.重量档==='重')issues.push('难搬上调后超过工序卡范围');
      else params.重量档=params.重量档==='轻'?'中':'重';
    }
    if(params.重量档==='轻')field('抓取',d.抓取,['容易','困难','满手']);
  }
  if(['A','P','H'].includes(family))field('放置',d.放置,['大约','松弛','紧密']);
  else{
    const kinds=unique((families.get(family)||[]).map(r=>r.条件.类型));
    field('类型',family==='B'?d.B类型:kinds[0],kinds);
    if(kinds.length===1&&!priority.类型)origins.类型='工序卡';
  }
  if(['A','P','H','B'].includes(family)||family==='Z'&&params.类型!=='固定或松开')
    band('距离档','距离cm',c.rules.参数.距离厘米);
  for(const k of ['数量','频率'])if(!valid(values[k])){
    if(values[k]!=null)issues.push(k+'需为正数');
    values[k]=k==='数量'&&family==='B'?1:(d[k]||1);origins[k]='默认参数';
  }
  if(family==='B'&&values.数量!==1)issues.push('首次启动只计一次，后续操作应分开');
  const sources=Object.fromEntries([...Object.keys(params),'数量','频率'].map(k=>[k,origins[k]||'默认参数']));
  return {params,sources,quantity:values.数量,frequency:values.频率};
}
function familyOf(code){return code==='VA'?'VA':code[0]}
export function project(row={},input={}){
  const c=config(), a={...blank,...input,parameters:{...input.parameters}};
  const manual=new Set(a.manualFields||[]),history=new Set(a.historyFields||[]);
  const hits=row.bpsHits||[],verbs=hits.filter(h=>h.primary&&h.kind==='verb');
  const verb=verbs.find(h=>h.word===a.verb)||verbs[0];
  const zen=unique([row.code,row.candidateCode,...(row.candidates||[]),...(row.alternatives||[])].map(codeOf)).filter(x=>c.allowed.has(x));
  const direct=c.allowed.has(a.mtmCode)?a.mtmCode:'';
  const prefer=unique([verb?.preferred,...(verb?.families||[])]).filter(f=>c.families.has(f));
  const process=a.actionFamily==='PROC'||a.evidence==='negated'||(!a.actionFamily&&['PTWSEC','PTBSEC'].includes(verb?.preferred));
  const originalFamily=a.actionFamily;
  let family=direct?familyOf(direct):c.families.has(originalFamily)?originalFamily:prefer[0]||(!row.projected&&zen[0]?familyOf(zen[0]):'');
  let guess=!family||!!a.guessed||!!row.technicalRecovery;
  const issues=[];
  if(!family)family=familyOf(c.fallback);
  if(a.mtmCode&&!direct){issues.push('原选择不在当前代码清单');delete a.mtmCode}
  if(direct){
    const fields=tied(direct);
    if(a.actionFamily!==family)delete a.parameters.类型;
    for(const [key,v] of Object.entries(fields)){
      const measure=key==='距离档'?'距离cm':key==='重量档'?'重量kg':null;
      if(measure&&a.parameters[measure]!=null){
        const ranges=state.config.rules.参数[measure==='距离cm'?'距离厘米':'重量公斤'];
        if(ranges.find(([,max])=>a.parameters[measure]<=max)?.[2]!==v){
          issues.push('选码与'+measure+'有差异，保留原始测量依据');
        }
      }
      a.parameters[key]=v;
    }
    a.linkedFields=Object.keys(fields);guess=false;
  }
  a.actionFamily=family;
  if(a.noCount==null)a.noCount=process||!!a.parallelGroup||!!row.supportOnly||!!row.technicalRecovery;
  const linked=new Set(a.linkedFields||[]);
  const resolved=resolve(a,row,family,history,manual,linked,issues);
  const {params,sources,frequency}=resolved;
  const unitOnly=!!(row.unitOnly&&family==='K'&&params.类型===tied('KA').类型&&
    !valid(a.quantity)&&!/(?:工站|设备|物料)配置/.test(sources.数量));
  const quantity=unitOnly?null:resolved.quantity;
  if(unitOnly){
    sources.数量='待核实';
    if(!a.noCount)issues.push('仅列 KA 单位，填写实际距离或台阶数后计时');
  }
  let codes=choices(family,params);
  const decided=!row.projected&&zen.find(x=>codes.includes(x));
  let code=direct||decided||codes[0];
  if(!direct&&!row.projected&&!row.code&&zen.length&&!decided&&!manual.size&&!history.size&&
     !Object.values(sources).some(s=>s==='原文明示'||s.endsWith('配置'))){
    code=zen.find(x=>familyOf(x)===family)||zen[0];
    guess=true;
  }
  if(guess&&!direct&&(!zen.length||row.projected)&&
    ![...manual,...history].some(k=>k==='actionFamily'||own(a.parameters,k)))code=c.fallback;
  if(!code){
    const near=[...c.byCode.keys()].filter(x=>familyOf(x)===family);
    const score=x=>Math.max(...c.byCode.get(x).map(set=>Object.entries(set).reduce((n,[k,v])=>
      n+(params[k]===v?(sources[k]==='人工修改'?8:sources[k]==='原文明示'?6:2):-1),0)));
    if(near.length){
      code=near.sort((a,b)=>score(b)-score(a))[0];
      issues.push('当前影响因素组合不在工序卡内，按最接近的条件推测');
    }
  }
  if(!code){code=zen.find(x=>familyOf(x)===family)||c.fallback;guess=true;issues.push('当前因素未唯一匹配工序卡')}
  if(code!==direct&&!codes.includes(code)&&!issues.length){
    const implied=tied(code);
    for(const k of Object.keys(params))if(!(k in implied)&&!['距离cm','重量kg'].includes(k)){delete params[k];delete sources[k]}
    for(const [k,v] of Object.entries(implied)){if(params[k]!==v)sources[k]='默认参数';params[k]=v}
    family=a.actionFamily=familyOf(code);
  }
  const notes=unique([...(issues||[]),row.technicalRecovery?'局部解析异常，请核实原文':null,
    !row.projected&&row.outputState==='已阻断'?row.reviewReason:null,a.issue,
    !row.projected&&row.reviewReason&&row.audit?.issues?.length?row.reviewReason:null,
    guess?'缺少明确依据，采用可编辑的推测代码':null,
    row.builtin?.conditional&&!manual.size&&!history.size?row.builtin.review:null,
    a.noCount?(row.supportReason||'暂不独立计入人工工时'):null]).map(x=>String(x).replace(/已阻断|无适用代码/g,'待核实'));
  const defaults=Object.keys(sources).filter(k=>sources[k]==='默认参数');
  const signature=JSON.stringify([state.config.rules.版本,code,params,quantity,frequency,!!a.noCount]);
  if(a.dailySignature&&a.dailySignature!==signature)a.dailyConfirmed=false;
  const explicit=!!(a.dailyConfirmed||(!row.projected&&row.eligible&&row.finalCode===code&&a.confirmation));
  const eligible=explicit&&!a.noCount&&!issues.length&&Number.isFinite(state.config.tmu[code]*quantity*frequency);
  const uncertain=guess||a.evidence==='inferred'||!!issues.length||!!row.technicalRecovery||(!row.projected&&row.outputState==='已阻断')||!!a.issue||a.evidence==='uncertain';
  const status=eligible?'已确认':a.noCount?'不计时':issues.length?'待核实':history.size?'历史纠正':
    manual.size?'人工修改':uncertain?'推测候选':defaults.length?'默认参数':'规则匹配';
  const unitTMU=state.config.tmu[code], product=unitTMU*quantity*frequency;
  const totalTMU=a.noCount||unitOnly||!Number.isFinite(product)?null:product;
  const seconds=totalTMU==null?null:totalTMU*state.config.secondsPerTMU;
  const sourceText=a.sourceText||a.quote||row.sourceText||'';
  const standardDescription=a.standardDescription||row.standardDescription||sourceText;
  const reason=notes.join('；')||(defaults.length?'使用默认参数 · '+defaults.join('、'):verb?.source||'依据工序卡匹配');
  const alternativeFamilies=unique(verbs.flatMap(h=>h.families||[])).filter(f=>c.families.has(f)&&f!==family);
  const alternatives=unique([...codes,...zen,...alternativeFamilies.flatMap(f=>{
    const p=resolve(a,row,f,history,manual,new Set(),[]);return choices(f,p.params);
  })]).filter(x=>x!==code);
  a.guessed=guess;a.sourceText=sourceText;a.standardDescription=standardDescription;
  a.dailyConfirmed=eligible||!!(explicit&&a.noCount);
  a.dailySignature=a.dailyConfirmed?signature:'';
  const reviewLevel=eligible?'已确认':status;
  const audit={...row.audit,defaultFields:defaults,issues:issues.map(message=>({message,status:'待核实'})),after:status,
    checks:{...row.audit?.checks,类别:family,影响因素:defaults.length?'默认参数':'已匹配',编码时值:status}};
  return {...row,input:a,projected:true,station:a.station,stepId:a.stepId||row.stepId||'',groupId:a.groupId,
    hand:a.hand,timestamp:a.timestamp,sourceText,standardDescription,actionFamily:family,parallelGroup:a.parallelGroup,
    bpsHits:hits,parameters:params,parameterSources:sources,quantity,frequency,code,
    candidates:alternatives,alternatives:alternatives.map(code=>({code,condition:'核对工序与参数'})),
    candidateCode:eligible?'':code,finalCode:eligible?code:'',eligible,
    unitTMU,totalTMU,estimatedSeconds:seconds,confirmedSeconds:eligible?seconds:null,outputState:status,
    status,reviewLevel,reviewStatus:reviewLevel,reviewReason:reason,nextAction:eligible?'':reason,reasonKind:status,
    audit,judgment:{...row.judgment,reason,suggestedCode:code,questions:notes,
      method:manual.size?'人工修改':history.size?'历史纠正':direct?'直接选码':row.builtin?.match==='exact'?'内置同句':row.builtin?'相似结构重编':verb?.source||status},
    assumptions:defaults.map(k=>k+' · 默认参数'),counts:{...row.counts,coding:quantity,frequency,basis:sources.数量},
    ruleVersion:state.config.rules.版本,ruleIds:unique([...(row.ruleIds||[]).filter(k=>!k.startsWith('P1:')),'P1:'+code.replace(/[123]$/,'')]),trace:row.trace||{events:[],relation:'原文'},context:row.context||{},semantics:row.semantics||{},
    codingUnit:{...row.codingUnit,outputState:status,code},semanticActionIds:row.semanticActionIds||[]};
}

function fromSegment(s,e,reason,only){
  const text=e?.quote||s.text;
  return {input:{sourceText:text,quote:text,hand:e?.hand||s.hand,station:s.station,groupId:s.groupId,stepId:s.stepId,
    timestamp:s.timestamp,object:e?.objectName||'',verb:e?.originalVerb||'',origin:e?.origin||'',target:e?.target||'',
    segmentIds:[s.id],fragments:[[s.id,text]],parallelGroup:e?.parallelGroup||'',evidence:'uncertain',issue:reason,
    noCount:only||!!e?.parallelGroup},semanticActionIds:e?[e.actionId]:[],supportOnly:only,supportReason:reason};
}
const supporting=e=>e.standalone===false||['hold','release','process'].includes(e.actionConcept)||
  ['未执行','结果状态','条件动作'].includes(e.relation)||['否定','未执行','计划','条件'].includes(e.executionStatus);
function decorate(result){
  const rows=result.rows||[], segments=result.segments||[], matched=result.matches||{}, excluded=new Map(), events=new Map();
  const order=new Map(segments.map((s,i)=>[s.id,i])),byId=new Map(segments.map(s=>[s.id,s]));
  const links=new Set(rows.flatMap(r=>r.semanticActionIds||[]));
  const covered=new Set(rows.flatMap(r=>r.input.segmentIds));
  const complete=new Set(rows.filter(r=>r.input.linkBasis?.startsWith('主体 ')).flatMap(r=>r.input.segmentIds));
  const add=(map,id,item)=>{if(!map.has(id))map.set(id,[]);map.get(id).push(item)};
  for(const e of result.semanticActions||[])add(events,e.sourceSegmentId,e);
  for(const e of result.excluded||[])add(excluded,e.segmentId,e);
  const missing=new Set(result.unmapped||[]);
  const fresh=result.mode!=='recode';
  let added=false;
  if(fresh)for(const s of segments){
    const group=events.get(s.id)||[], suppressed=excluded.get(s.id)||[];
    for(const e of group){
      if(complete.has(s.id)||links.has(e.actionId)||!missing.has(e.actionId)||supporting(e))continue;
      // A verb inside excluded evidence cannot re-create an independent row.
      if(suppressed.some(x=>e.evidenceSpan&&x.start<=e.evidenceSpan[0]&&x.end>=e.evidenceSpan[1]))continue;
      rows.push(fromSegment(s,e,'独立事件待核实',false));covered.add(s.id);added=true;
    }
    if(covered.has(s.id))continue;
    const only=!!suppressed.length||!group.length||group.every(supporting);
    rows.push(fromSegment(s,null,suppressed[0]?.reason||'原文保留，独立操作待核实',only));
    added=true;
  }
  if(added)rows.sort((a,b)=>order.get(a.input.segmentIds[0])-order.get(b.input.segmentIds[0]));
  const byEvent=new Map((result.semanticActions||[]).map(e=>[e.actionId,e]));
  return rows.map((r,i)=>{
    const input={...r.input},ids=input.segmentIds||[],s=byId.get(ids[0]);
    const ev=(r.semanticActionIds||[]).map(id=>byEvent.get(id)).filter(Boolean);
    const hits=ids.flatMap(id=>matched[id]||[]);
    const relevant=hits.filter(h=>!ev.length||ev.some(e=>e.sourceSegmentId===h.segmentId&&
      (!e.evidenceSpan||h.end>e.evidenceSpan[0]&&h.start<e.evidenceSpan[1])));
    const refs=ids.flatMap(id=>excluded.get(id)||[]);
    const only=!!(ev.length&&ev.every(supporting))||!!(refs.length&&refs.some(e=>e.quote&&e.quote.trim()===(input.quote||input.sourceText).trim()));
    if(input.noCount==null&&only)input.noCount=true;
    if(input.noCount==null&&ev.some(e=>e.relation==='重复观察'||e.relation==='未执行'))input.noCount=true;
    if(!input.verb)input.verb=ev[0]?.originalVerb||relevant.find(h=>h.kind==='verb'&&h.primary)?.word||'';
    if(!input.object)input.object=ev[0]?.objectName||relevant.find(h=>h.kind==='noun'&&h.primary)?.word||'';
    if(!input.tool)input.tool=ev[0]?.tool||relevant.find(h=>h.kind==='tool'&&h.primary)?.word||'';
    if(!input.stepId)input.stepId=r.stepId||String(i+1);
    if(!input.standardDescription)input.standardDescription=r.standardDescription||'';
    return project({...r,industrial:ev,bpsHits:relevant,material:s?.material||'',equipment:s?.equipment||'',
      skipped:refs,supportOnly:only||r.supportOnly,supportReason:r.supportReason||refs[0]?.reason},input);
  });
}
// Project a whole reviewed group atomically. Original rows remain available
// until the personal ledger has checked for edits under the previous layout.
function withReferences(result,legacy){
  const plans=result.referencePlans||[];
  if(!plans.length||result.mode==='recode')return {rows:legacy};
  const owners=new Map(),groups=[];
  for(const {units,segmentIds,...info} of plans){
    const group={units,info,old:[],rows:[],key:segmentIds[0]};
    groups.push(group);
    for(const id of segmentIds)owners.set(id,group);
  }
  const chunks=[];
  for(const row of legacy){
    const ids=row.input.segmentIds||[], g=owners.get(ids[0]);
    if(g&&ids.every(id=>owners.get(id)===g)){
      if(!g.old.length)chunks.push(g);
      else if(chunks.at(-1)!==g)g.unsafe=true;
      g.old.push(row);
    }else{
      for(const id of ids)if(owners.has(id))owners.get(id).unsafe=true;
      chunks.push({old:[row],rows:[row]});
    }
  }
  const drafted=[];
  for(const g of groups){
    if(!g.old.length)continue;
    if(g.unsafe||g.old.some(r=>r.input.linkBasis?.startsWith("主体 ")||(r.supportReason||"").includes("伴随撤手"))||g.old.some(r=>r.eligible||r.input.manualFields?.length||r.input.boundary||r.input.confirmation||r.technicalRecovery)){
      g.rows=g.old;continue;
    }
    const builtin={...g.info,group:g.key};
    if(!g.units.length){
      g.rows=g.old.map(r=>project({...r,builtin,supportReason:g.info.review,
        codingUnit:{...r.codingUnit,basis:g.info.review,decision:'内置同句 · 不独立计时'}},
        {...r.input,noCount:true}));
    }else{
      for(const r of g.units)drafted.push({...r,builtin});
    }
  }
  // Decorate together so that building the event and evidence indexes remains linear.
  if(drafted.length){
    const revised=decorate({...result,mode:'recode',rows:drafted});
    for(const r of revised)owners.get(r.builtin.group).rows.push(r);
    for(const g of groups){
      if(!g.units.length||g.rows===g.old||!g.old.length)continue;
      // When different worksheets use incompatible profiles, retain the local
      // analysis instead of quietly replacing the worker's card decision.
      if(g.units.length!==g.rows.length||g.units.some((r,i)=>g.rows[i].code!==r.code)){
        g.rows=g.old;continue;
      }
      const used=new Set(g.rows.flatMap(r=>r.semanticActionIds));
      const covered=new Set(g.rows.flatMap(r=>r.input.segmentIds));
      // Preserve independent negative, automatic and stationary passages for review.
      // An interval absorbed by a reviewed unit must not reappear as a second charge.
      const context=g.old.filter(r=>r.input.noCount&&
        !r.semanticActionIds.some(id=>used.has(id))&&r.input.segmentIds.every(id=>!covered.has(id)));
      for(const row of context){
        const offset=row.originalEvidence?.[0]?.absoluteStart;
        const i=offset==null?-1:g.rows.findIndex(r=>r.originalEvidence?.[0]?.absoluteStart>offset);
        g.rows.splice(i<0?g.rows.length:i,0,row);
      }
    }
  }
  const revised=chunks.filter(c=>c.old!==c.rows&&c.rows.length);
  if(!revised.length)return {rows:legacy};
  const rows=chunks.flatMap(c=>c.rows);
  return {rows,layout:{legacy,rows,chunks}};
}
function numberGroups(rows){
  const counts=new Map(),seen=new Set(),supplied=new Map();
  for(const r of rows){
    if(!r.builtin||r.memory?.fields?.includes('sequence'))seen.add(r.stepId);
    else if(r.suppliedStep)supplied.set(r.suppliedStep,(supplied.get(r.suppliedStep)||0)+1);
  }
  return rows.map((r,i)=>{
    if(!r.builtin||r.memory?.fields?.includes('sequence'))return r;
    const key=r.suppliedStep||r.groupId||'';
    let n=(counts.get(key)||0)+1;
    let stepId=r.suppliedStep&&supplied.get(key)===1?key:key?key+'.'+n:String(i+1);
    while(seen.has(stepId))stepId=key?key+'.'+(++n):String(++n);
    counts.set(key,n);seen.add(stepId);
    return r.stepId===stepId?r:{...r,stepId,input:{...r.input,stepId}};
  });
}

export function summarize(result){
  const rows=result.rows,secondsPerTMU=state.config.secondsPerTMU;
  let estimatedTMU=0,confirmedTMU=0,omittedCount=0,formal=0;
  const codes=new Map();
  for(const r of rows){
    if(r.totalTMU==null)omittedCount++;
    estimatedTMU+=r.totalTMU||0;
    if(r.eligible){confirmedTMU+=r.totalTMU||0;formal++}
    for(const id of r.semanticActionIds||[])codes.set(id,r.outputState);
  }
  const candidateTMU=estimatedTMU-confirmedTMU;
  result.timing={source:state.config.timeSource,...result.timing,secondsPerTMU,estimatedTMU,confirmedTMU,candidateTMU,
    estimatedSeconds:estimatedTMU*secondsPerTMU,confirmedSeconds:confirmedTMU*secondsPerTMU,
    candidateSeconds:candidateTMU*secondsPerTMU,omittedCount,incomplete:omittedCount>0};
  for(const e of result.semanticActions||[])e.outputState=codes.get(e.actionId)||'不独立计码';
  result.unmapped=(result.unmapped||[]).filter(id=>!codes.has(id));
  const info=result.diagnostics?.input||result.inputStats;
  if(info)Object.assign(info,{units:rows.length,formal,candidates:rows.length,pending:rows.length-formal,
    unresolvedIds:[],reason:''});
  return result;
}
export async function daily(result,learn=true){
  if(!result.rows||result.diagnostics?.cancelled)return result;
  const {rows,layout}=withReferences(result,decorate(result));
  result.rows=rows;
  delete result.referencePlans;
  if(learn&&result.mode!=='recode'){
    try{
      const revised=await recall(result.rows,project,layout);
      if(revised.usageWarning)result.notice=revised.usageWarning;
      if(revised.length)result.rows=revised;
      else if(result.rows.length){
        const first=result.rows[0];
        result.rows=[project({...first,supportReason:'历史纠正排除了该操作，原文留作核对'},{...first.input,noCount:true})];
      }
    }catch(e){result.notice='未能读取本机纠正记录，已保留词库结果。'+e.message}
  }
  if(layout)result.rows=numberGroups(result.rows);
  if(result.rows.some(r=>r.technicalRecovery)||result.diagnostics?.status==='分段恢复')
    result.notice=[result.notice,'部分片段解析异常，已保留分段结果与原文。'].filter(Boolean).join(' ');
  return summarize(result);
}
