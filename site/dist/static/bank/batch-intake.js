// The intake worker has no reference to the prediction engine. Use the bank
// decoder, validation and quoting rules for both paste and file paths.
import {COL,rec,readText,readXlsx,inspect,locate,asCsv} from './protocol.mjs?v=112';

const tsvCell=v=>/["\t\r\n]/.test(v)?'"'+v.replaceAll('"','""')+'"':v;
const sheet=(k,rows)=>[COL[k],...rows.map(r=>r.x)].map(x=>x.map(tsvCell).join('\t')).join('\n');
const describe=({r,msg})=>locate(r.k,r.line,r.x[0],r.x[1])+'，'+msg;
const issue=p=>({line:p.r.line,message:describe(p),error:p.level==='error'});
const rowKey=r=>JSON.stringify(r.x.slice(0,2));
const check=(ok,why)=>{if(!ok)throw Error(why)};
const field=v=>v==null?'':typeof v==='object'?JSON.stringify(v):String(v);
export function answerRows(id,units){
  return (units||[]).map(u=>rec('a',[id,u.unitId,u.invalidCode||u.codes?.[0],u.quantity,u.status,
    u.segmentIds?.join('|'),u.sourceEvidence,u.standardDescription,u.frequency,u.parameters,
    u.parameterSources,u.reviewNote].map(field),'已审核'));
}
export const answerText=rows=>sheet('a',rows);
export const submission=rows=>asCsv('a',rows,false);

async function decode({file,text='',plain},kind){
  if(file){
    const ext=file.name.split('.').pop().toLowerCase();
    check(['csv','xlsx','txt','tsv'].includes(ext),'请导入 Excel、CSV 或制表符文本。');
    check(file.size<=(ext==='xlsx'?12000000:64000000),'文件过大，请清理多余单元格后再导入。');
    let bytes;
    try{bytes=await file.arrayBuffer()}
    catch{throw Error('无法读取'+(kind==='q'?'题目':'答案')+'文件，请重新选择本地文件。')}
    if(ext==='xlsx')return readXlsx(kind,bytes);
    try{text=new TextDecoder('utf-8',{fatal:true}).decode(bytes)}
    catch{throw Error('请另存为 UTF-8 文本或 Excel 文件。')}
    return readText(kind,text,ext!=='csv');
  }
  check(text.trim(),'请先粘贴内容或选择文件。');
  check(text.length<=64000000,'粘贴内容过长，请使用文件导入。');
  if(kind==='q'&&plain){
    check(!text.includes('\t')&&!/^"?题号"?[,，]/.test(text),'含表格列的内容请按题目表导入。');
    const items=plain==='one'?[text]:text.split(/\r\n?|\n/).filter(v=>v.trim());
    return items.map((v,i)=>rec('q',[String(i+1).padStart(3,'0'),v],i+2));
  }
  return readText(kind,text,true);
}
function summary(problems){
  const errors=problems.filter(p=>p.level==='error');
  const cautions=problems.filter(p=>p.level!=='error'&&p.level!=='missing');
  return {errors:errors.length,warnings:cautions.length,
    issues:[...errors,...cautions].slice(0,20).map(issue)};
}
export async function questions(data){
  const rows=await decode(data,'q');
  check(rows.length,'只有表头，请在题目表中填写题目。');
  const {qmap,errors}=inspect(rows,[]);
  const bad=new Set(errors.map(p=>p.r));
  const result={...summary(errors),total:rows.length,valid:rows.length-bad.size,
    duplicates:[...qmap.values()].filter(g=>g.length>1).length,
    empty:rows.filter(r=>!r.x[1].trim()).length,
    leaking:new Set(errors.filter(p=>p.msg.includes('疑似含')).map(p=>p.r)).size};
  if(data.file||data.plain)result.text=sheet('q',rows);
  if(data.commit&&!errors.length)
    result.questions=rows.map(({x:[caseId,sourceText]})=>({caseId,sourceText,sourceType:data.sourceType}));
  return result;
}

// Merge only by exact case and unit identity. A partial amendment may start at
// U02 when U01 has already been reviewed. Never reorder new rows to fit a gap.
function mergeUnits(saved,incoming){
  if(!saved.length)return incoming;
  const present=new Set(incoming.map(r=>r.x[1]));
  const rows=[];
  let offset=0;
  for(const r of incoming){
    const index=Number(r.x[1].slice(1))-1;
    while(offset<saved.length&&offset<index){
      const prior=saved[offset++];
      if(!present.has(prior.x[1]))rows.push(prior);
    }
    rows.push(r);
  }
  for(const prior of saved.slice(offset))if(!present.has(prior.x[1]))rows.push(prior);
  return rows;
}
export const part=role=>role==='learn'?'learn':'holdout';
function splitRows(rows,entries,replace){
  const incoming=new Map(),groups=[];
  for(const r of rows){
    const id=r.x[0];
    if(!incoming.has(id))incoming.set(id,[]);
    incoming.get(id).push(r);
  }
  for(const [id,received] of incoming){
    const e=entries.get(id);
    const prior=replace?[]:answerRows(id,e?.units);
    const combined=mergeUnits(prior,received);
    groups.push({id,e,received,combined});
  }
  return groups;
}
// Preserve locally conflicting fields for the bank adapter to isolate, just
// as in manual grading. Structural errors never enter a submission.
const localConflict=/^(代码必须是|当前状态没有正式|证据不能在本题)/;
export async function answers(data){
  check(data.canSubmit||data.canScore,'预测尚未冻结，无法读取答案。');
  const rows=await decode(data,'a');
  check(rows.length,'只有表头，请在答案表中填写参考单元。');
  const entries=new Map(data.entries.map(e=>[e.caseId,e]));
  const groups=splitRows(rows,entries,data.replace);
  const original=new Set(rows);
  const qs=data.entries.map(e=>rec('q',[e.caseId,e.sourceText],'已冻结'));
  const {problems,matched,orphans}=inspect(qs,groups.flatMap(g=>g.combined));
  const issues=problems.filter(p=>original.has(p.r)).map(p=>localConflict.test(p.msg)?
    {...p,level:'warn',msg:p.msg+' 仅隔离冲突部分。'}:p);
  const byId=new Map(data.entries.map(e=>[e.caseId,new Set(e.segments)]));
  for(const r of rows){
    const [id,,,,,segments,,,,params,sources]=r.x;
    if(entries.get(id)?.excluded)issues.push({r,level:'error',msg:'已锁定为无首答，不能用于学习。'});
    const missing=segments.split('|').find(v=>v&&!byId.get(id)?.has(v));
    if(missing&&entries.has(id))issues.push({r,level:'warn',msg:'片段列表中 '+missing+' 无法定位，将隔离核实。'});
    for(const value of [params,sources])if(value.includes('B类型')){
      try{
        const obj=JSON.parse(value);
        if(Object.hasOwn(obj,'类型')&&Object.hasOwn(obj,'B类型')&&obj['类型']!==obj['B类型'])
          issues.push({r,level:'error',msg:'参数 B类型 与 类型 不一致。'});
      }catch{ /* the protocol parser already located the field */ }
    }
  }
  const invalid=new Set(issues.filter(p=>p.level==='error').map(p=>p.r));
  const selected=new Set(data.reviewIds||[]);
  const unknown=[...selected].filter(id=>!entries.has(id));
  check(!data.reviewed||!unknown.length,'审核清单中有本批不存在的题号，请检查前导零和分隔符。');
  const scoped=id=>data.reviewed===true&&(!data.partial||selected.has(id));
  const queues={learn:[],holdout:[],pending:[]};
  const seen=new Set();
  let missing=0,eligible=0,revised=0;
  for(const {id,e,received,combined} of groups){
    if(e)seen.add(id);
    const ready=combined.filter(r=>!invalid.has(r));
    // A missing predecessor or duplicate must never renumber another unit.
    const firstGap=ready.findIndex((r,i)=>r.x[1]!=='U'+String(i+1).padStart(2,'0'));
    if(firstGap>=0)ready.splice(firstGap);
    const subset=ready.length!==combined.length;
    if(subset&&e?.units?.length)ready.length=0;
    const accepted=new Set(ready.filter(r=>original.has(r)));
    if(e&&accepted.size){
      eligible++;
      if(e.units?.length)revised++;
      if(scoped(id)){
        for(const r of ready)queues[part(e.role)].push({...r,revision:e.reviewRevision||0});
      }
    }else if(e&&!e.units?.length)missing++;
    for(const r of received)if(!accepted.has(r)||!scoped(id)){
      queues.pending.push({...r,role:e?.role,invalid:!accepted.has(r)});
    }
  }
  for(const e of data.entries)if(!seen.has(e.caseId)&&!e.units?.length)missing++;
  const result={...summary(issues),total:rows.length,matched,missing,orphans,eligible,revised,
    duplicates:issues.filter(p=>p.msg.includes('单元ID重复')).length,
    reviewed:new Set([...queues.learn,...queues.holdout].map(r=>r.x[0])).size,
    toLearn:new Set(queues.learn.map(r=>r.x[0])).size,toScore:new Set(queues.holdout.map(r=>r.x[0])).size,
    pending:queues.pending.length};
  if(data.file)result.text=sheet('a',rows);
  if(data.commit){
    if(data.reviewed&&data.partial)check(selected.size&&[...selected].some(id=>seen.has(id)),
      '请为本次提交指定至少一个匹配题号，每行一个。');
    return {result,queues,keys:rows.map(rowKey)};
  }
  return result;
}

// Semantically compare a saved answer and the reviewed wire rows. The engine
// canonicalizes numeric strings and the bank's B类型 alias on entry.
function canonical(r){
  const x=r.x.slice();
  for(const col of [3,8])if(x[col]!=='')x[col]=Number(x[col]);
  for(const col of [9,10])if(x[col]){
    const obj=JSON.parse(x[col]);
    if(Object.hasOwn(obj,'B类型')){obj['类型']=obj['B类型'];delete obj['B类型']}
    x[col]=Object.entries(obj).sort(([a],[b])=>a<b?-1:a>b?1:0);
  }
  return x.map(v=>typeof v==='string'?v.replace(/\r\n?/g,'\n'):v);
}
export function sameAnswer(entry,rows){
  if(!entry?.units?.length||entry.units.length!==rows.length)return false;
  const saved=answerRows(entry.caseId,entry.units);
  return rows.every((r,i)=>JSON.stringify(canonical(r))===JSON.stringify(canonical(saved[i])));
}
