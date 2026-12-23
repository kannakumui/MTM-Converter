// Batch parsing is local. The only object that enters parse/predict on the
// first pass is a question with explicitly allowed fields.
import * as db from './store.js?v=112';
import * as queue from './auto-store.js?v=112';
import {checkPrivacy,digest,ensure,unique} from './backup.js';
import {partition,groupVersion} from './assessment.js?v=112';

const keys=(obj,allowed)=>obj && typeof obj==='object'&&!Array.isArray(obj)&&
  Object.keys(obj).every(k=>allowed.includes(k));
const idPattern=/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,69}$/;
const questionFields=['caseId','sourceText','sourceType','station','scenarioGroup'];
const options=['kind','seed','validationPercent','testPercent','validationIds','testIds'];

function* blocks(cases){
  // Keep the transport bounded even for large natural-language cells.
  let group=[],size=0;
  for(const item of cases){
    const bytes=JSON.stringify(item).length;
    if(group.length>=128 || size+bytes>8e6){if(group.length)yield group;group=[];size=0}
    group.push(item);size+=bytes;
  }
  if(group.length)yield group;
}

export async function checkVersion(task,ctx){
  const meta=await ctx.core('meta',{});
  ensure(task.groupVersion===groupVersion && ['modelVersion','ruleHash','ruleVersion','settingsHash','analysisRevision'].every(
    key=>meta[key] && meta[key]===task.meta[key]) &&
    (task.mode!=='embedded' || task.deviceHash===await digest(ctx.deviceIdentity||'')),
    '分组、模型、设备、分句器、规则或配置已变更。原结果已保留，请恢复原配置后继续。');
}

// Build a question-only transitive closure over older sources. Repeated
// holdouts may be diagnosed, but never advertised as fresh evidence.
async function guardHistory(ctx,entries){
  const prior=await db.familyIndex(entries.every(queue.isStudy)?'eval':undefined);
  const history=[];
  // Automatically created questions carry immutable, versioned lineage.
  // Re-extract only for older/manual records lacking these question keys.
  const fresh=[];
  for(const row of prior){
    if(row.groupVersion===groupVersion&&row.groupKeys?.length){
      history.push({...row,originalFamily:row.family,question:row});
    }else fresh.push(row);
  }
  for(const block of blocks(fresh)){
    ensure(!ctx.cancelled(),'分组已取消。');
    const questions=block.map(({caseId,sourceText,scenarioGroup,sourceType})=>
      ({caseId,sourceText,scenarioGroup:scenarioGroup||'',sourceType}));
    const {families,groupKeys}=await ctx.core('groupKeys',{questions});
    history.push(...block.map((row,i)=>({...row,originalFamily:row.family,question:questions[i],groupKeys:[row.family,...groupKeys[i]],family:families[i]})));
  }
  const all=[...entries,...history];
  const {groups}=partition({questions:all.map((e,i)=>({caseId:'Q'+i,scenarioGroup:e.question.scenarioGroup})),
    purpose:'learn',families:all.map(e=>e.family),groupKeys:all.map(e=>e.groupKeys)});
  const units=new Map();
  all.forEach((entry,i)=>{
    const id=groups[i];
    if(!units.has(id))units.set(id,{prior:new Set(),roles:new Set(),families:new Set()});
    const info=units.get(id);
    info.families.add(entry.family);
    if(i<entries.length)info.roles.add(entry.role);
    else{
      info.prior.add(entry.purpose);
      info.families.add(entry.originalFamily);
    }
  });
  let repeated=0;
  entries.forEach((e,i)=>{
    const info=units.get(groups[i]);
    ensure(info.roles.size===1,'与历史记录存在共同来源，请将关联题目放在同一组。');
    if(queue.isStudy(e)){
      ensure(!info.prior.has('eval'),'题号 '+e.caseId+' 与历史评估来源重合，不能转为学习来源。');
      return;
    }
    e.excludeFamilies=[...info.families];
    if(info.prior.size){
      repeated++;
      e.excluded=info.prior.has('learn')?'与历史学习来源重合，已过滤同源经验':'曾用于评估，不能作为新盲测';
    }
  });
  return repeated;
}

export async function start(body,ctx){
  const started=performance.now();
  ensure(keys(body,['taskId','questions','mode','purpose','split','toggle']) &&
    (!body.split || keys(body.split,options)),'作答请求仅允许题目和分组配置。');
  const {questions,mode='local',purpose='learn',split,toggle=false}=body;
  ensure(['embedded','local'].includes(mode) && ['learn','split','eval'].includes(purpose) &&
    typeof toggle==='boolean' && (!body.taskId || idPattern.test(body.taskId)),'任务编号、用途或模式无效。');
  unique(questions,q=>q.caseId,'题目');
  ensure(questions.length && questions.every(q=>keys(q,questionFields)),'请仅提交题号、原文和题目来源。');
  checkPrivacy(body);
  const fingerprint=await digest(questions);
  const identity=await digest([body.taskId||'',fingerprint,purpose,mode,split||null,toggle]);
  const old=await queue.findTask(identity);
  if(old)return old;
  const id=body.taskId||'A-'+crypto.randomUUID();
  const meta=await ctx.core('meta',{});
  const cases=[],families=[],groupKeys=[];
  for(const part of blocks(questions)){
    ensure(!ctx.cancelled(),'任务已取消，尚未开始作答。');
    ctx.progress({learning:true,batchId:id,stage:'校验题目与分组',done:cases.length,total:questions.length});
    const doc=await ctx.core('parse',{kind:'questions',format:'json',
      text:JSON.stringify({schema:'mtm-learning-questions/1',batchId:id,cases:part})});
    cases.push(...doc.cases);families.push(...doc.families);groupKeys.push(...doc.groupKeys);
  }
  const {roles,groups,seed,version,warnings}=partition({questions:cases,families,groupKeys,purpose,split});
  const entries=cases.map((question,i)=>({caseId:question.caseId,question,role:roles[i],
    family:families[i],group:groups[i],groupKeys:groupKeys[i],arms:{}}));
  const repeated=await guardHistory(ctx,entries);
  if(repeated)warnings.push(repeated+' 道题与历史来源重合，仅供诊断，已排除新题统计。');
  if(purpose==='eval')warnings.push('仅对照当前知识增强开关，不归因于某次学习。');
  const count=role=>roles.filter(r=>r===role).length;
  const learnCount=count('learn'),k0=await db.headVersion();
  const task={id,identity,purpose,mode,toggle,meta:{...meta,knowledgeVersion:k0},fingerprint,
    seed,groupVersion:version,
    split:split?{kind:split.kind,validationPercent:split.validationPercent,testPercent:split.testPercent}:null,
    deviceHash:await digest(ctx.deviceIdentity||''),
    total:cases.length,learnCount,validationCount:count('validation'),testCount:count('test'),
    warnings,k0,k1:learnCount?null:k0,phase:learnCount?'answering':'evaluating',
    round:0,publishedRound:0,elapsedMs:Math.round(performance.now()-started),studyLocked:!learnCount,evalLocked:false};
  ensure(!ctx.cancelled(),'任务已取消，尚未开始作答。');
  return queue.createTask(task,entries);
}

export async function parseAnswers(body,task,cases,study,ctx){
  ensure(body.reviewed===true && typeof body.text==='string' && body.text.trim(),
    '只允许提交已人工审核的范围。未审核内容请先保留在待审区。');
  const rows=cases.filter(row=>queue.isStudy(row)===study);
  const byId=new Map(rows.map(row=>[row.caseId,row]));
  ensure(rows.length,'本任务没有对应的审核分区。');
  const batchId=rows[0].batchId;
  const {prepare}=await import('../bank/bridge.mjs?v=112');
  const {request}=await prepare('grade',{text:body.text,batchId,reviewed:true,format:'bank'},
    await queue.questions(batchId),ctx.core,digest);
  const doc=JSON.parse(request.text);
  const changes=[];
  for(const part of blocks(doc.cases)){
    const parsed=await ctx.core('parse',{kind:'answers',batchId,reviewed:true,format:'json',
      text:JSON.stringify({...doc,cases:part})});
    ensure(parsed.ruleVersion===task.meta.ruleVersion,'审核规则已变化，请恢复任务配置。');
    for(const a of parsed.cases){
      const row=byId.get(a.caseId);
      ensure(row,'题号与本次审核用途不匹配。');
      if(row.arms.first?.excluded)continue;
      const answer={...a,ruleVersion:parsed.ruleVersion,reviewedByUser:true};
      const old=await queue.recordFor(row);
      if(JSON.stringify(old?.answer)!==JSON.stringify(answer))changes.push({row,answer});
    }
  }
  return changes;
}
