// Bank V1.0. Keep the approved wire format separate from the private job
// envelope. Import this module on demand, exclusively in the engine worker.
import {COL,rec,readText,readXlsx,inspect,locate,asCsv,makeFile,nameOf} from './protocol.mjs?v=112';

function message({r,msg}){
  return locate(r.k,r.line,r.x[0],r.x[1])+'，'+msg;
}
function bad(r,msg){throw Error(message({r,msg}))}
async function read(k,body){
  let rows;
  if(body.buffer){
    const xlsx=body.ext==='xlsx';
    if(body.buffer.byteLength>(xlsx?12000000:64000000))throw Error('文件过大，请分批导入。');
    if(xlsx)rows=await readXlsx(k,body.buffer);
    else {
      let text;
      try{text=new TextDecoder('utf-8',{fatal:true}).decode(body.buffer)}
      catch{throw Error('请导入 UTF-8 编码的 CSV。')}
      rows=readText(k,text);
    }
  }else rows=readText(k,body.text,true);
  if(!rows.length)throw Error('只有表头，请先在模板中填写'+(k==='q'?'题目':'答案')+'。');
  return rows;
}
function validate(qs,as,local=false){
  const check=inspect(qs,as);
  // Keep the wire schema strict. Retain a locally conflicting label for audit only.
  const isolated=local?check.errors.filter(p=>p.r.k==='a'&&/^(代码必须是|当前状态没有正式|证据不能在本题)/.test(p.msg)):[];
  for(const {r,msg} of isolated) r.reviewIssue=msg;
  const errors=check.errors.filter(p=>!isolated.includes(p));
  if(errors.length){
    const messages=errors.slice(0,3).map(message).join('\n');
    throw Error((errors.length>1?'共 '+errors.length+' 项错误。':'')+messages.slice(0,540));
  }
  return [...isolated,...check.problems.filter(p=>['csv','warn'].includes(p.level))];
}

const tsv=rows=>rows.map(row=>row.map(v=>/["\t\r\n]/.test(v)?
  '"'+v.replace(/"/g,'""')+'"':v).join('\t')).join('\r\n');

export async function sourceRows(body){
  const rows=await read('q',body);
  validate(rows,[]);
  return rows.map(r=>r.x);
}
export async function handle(path,body){
  if(path==='bank/ordinary')return ordinary(body);
  if(path==='bank/source'){
    const rows=await sourceRows(body);
    return {text:tsv([COL.q,...rows]),count:rows.length};
  }
  const k=body.kind==='answers'?'a':'q';
  if(path==='bank/header')return {text:tsv([COL[k]])};
  if(path!=='bank/template'||!['csv','xlsx'].includes(body.format))throw Error('未知题库格式');
  return download(k,[],body.format);
}

async function download(k,rows,format){
  const blob=makeFile(k,rows,format);
  return {name:nameOf(k,format,!rows.length),bytes:await blob.arrayBuffer(),type:blob.type};
}
function fields(text,r){
  if(!text)return;
  const p=JSON.parse(text);
  // B类型 is the bank spelling of the engine's 类型. Never mutate the
  // original cells used for re-export.
  if(Object.hasOwn(p,'B类型')){
    if(Object.hasOwn(p,'类型')&&p.类型!==p.B类型)bad(r,'B类型与类型不一致。');
    p.类型=p.B类型;
    delete p.B类型;
  }
  return p;
}
function answerCases(rows,entries){
  const known=new Map(entries.map(e=>[e.caseId,new Set(e.question.segments.map(s=>s.id))]));
  const cases=new Map();
  for(const r of rows){
    const [caseId,unitId,code,n,status,list,sourceEvidence,standardDescription,f,p,s,reviewNote]=r.x;
    if(!cases.has(caseId))cases.set(caseId,{caseId,expectedUnits:[]});
    const segmentIds=list?list.split('|'):undefined;
    for(const id of segmentIds||[])if(!known.get(caseId)?.has(id))
      r.reviewIssue='指定的原文片段不存在 '+id;
    cases.get(caseId).expectedUnits.push({
      unitId,reviewIssue:r.reviewIssue,invalidCode:r.reviewIssue?code:undefined,codes:code&&!r.reviewIssue?[code]:[],status,sourceEvidence,standardDescription,segmentIds,
      quantity:n===''?undefined:Number(n),frequency:f===''?undefined:Number(f),
      parameters:fields(p,r),parameterSources:fields(s,r),reviewNote:reviewNote||undefined
    });
  }
  return [...cases.values()];
}

export async function prepare(path,body,entries,core,digest){
  const kind=path==='start'?'questions':path==='grade'?'answers':body.kind;
  const q=kind==='questions', k=q?'q':'a';
  const rows=await read(k,body);
  const warnings=validate(q?rows:entries.map(e=>rec('q',[e.caseId,e.question.sourceText],'已冻结')),q?[]:rows,!q&&path!=='bankExport');
  const answers=q?null:answerCases(rows,entries);
  if(path==='bankExport'){
    if(!['xlsx','csv'].includes(body.fileType))throw Error('请选择 Excel 或 CSV。');
    if(body.fileType==='csv'&&warnings.some(p=>p.level==='csv'))throw Error('含可能被识别为公式的内容，请导出 XLSX。');
    return download(k,rows,body.fileType);
  }
  const doc=q?{
    schema:'mtm-learning-questions/1',
    batchId:body.bankBatch||'B'+(await digest(rows.map(r=>r.x))).slice(0,16),
    cases:rows.map(({x:[caseId,sourceText]})=>({caseId,sourceText,sourceType:body.sourceType||'synthetic'}))
  }:{
    schema:'mtm-learning-answers/1',batchId:body.batchId,
    ruleVersion:(await core('meta',{})).ruleVersion,reviewedByUser:false,
    cases:answers
  };
  const {buffer,ext,bankBatch,...rest}=body;
  const request={...rest,kind,text:JSON.stringify(doc),format:'json'};
  return {request,bankText:path==='preview'?asCsv(k,rows,false):null,
    unitCount:q?0:rows.length,warnings:warnings.slice(0,6).map(message)};
}

// A separate adapter for ordinary spreadsheets. Reserved headers always go
// through the frozen V1.0 parser, including cell types, order and sheet name.
async function ordinary(body){
  const {actionColumn,tableType,protectSource}=await import('./hint.js?v=112');
  let rows;
  if(body.ext==='xlsx'){
    if(!body.buffer||body.buffer.byteLength>12000000)throw Error('请导入 12 MB 以内的 Excel 表。');
    rows=await readXlsx('data',body.buffer);
  }else{
    let raw=body.text;
    if(body.buffer){
      try{raw=new TextDecoder('utf-8',{fatal:true}).decode(body.buffer)}
      catch{throw Error('请将原文表保存为 UTF-8 CSV。')}
    }
    if(typeof raw!=='string'||raw.length>64000000)throw Error('请按工站分批导入原文表。');
    rows=readText('data',raw,true).filter(r=>r.x.some(x=>x.trim()));
  }
  if(!rows.length)throw Error('未找到原文。');
  const first=rows[0].x;
  const kind=tableType(first);
  if(kind==='answer'||rows.some(r=>tableType(r.x)==='answer'))
    throw Error('存在答案或审核列，请单独导入原文，答案请在学习中心提交。');
  if(kind==='broken')throw Error('题目表头不完整，请核对「题号、题目」或只导入原文列。');
  if(kind==='bank'){
    const source=await handle('bank/source',body);
    return {...source,format:'bank'};
  }
  const width=rows.reduce((n,r)=>Math.max(n,r.x.length),0);
  const knownHeader=kind==='table'||first.some(c=>/^(?:编号|序号|工站|工位|时间戳|步骤|序列|时间|备注|ID|动作|描述|操作|内容|名称|step|station|index|time)$/i.test(c.trim()));
  const known=first.map((x,i)=>actionColumn.test(x.trim())?i:-1).filter(i=>i>=0);
  let index=body.column;
  if(index==null){
    if(known.length===1)index=known[0];
    else if(width===1)index=0;
    else{
      const choices=[];
      for(let i=0;i<width;i++){
        const firstRow=rows[0]?.x[i]||'',next=rows[1]?.x[i]||'';
        if(firstRow||next||rows.some(r=>r.x[i]))choices.push({index:i,label:firstRow.slice(0,50),example:next.slice(0,65)});
      }
      return {choices,hasHeader:knownHeader};
    }
  }
  if(!Number.isInteger(index)||index<0||index>=width)throw Error('请选择原文所在列。');
  const start=(body.hasHeader??knownHeader)?1:0;
  const values=rows.slice(start).map(r=>r.x[index]).filter(x=>x?.trim());
  if(!values.length)throw Error('所选列没有动作描述。');
  for(const value of values)protectSource(value);
  const text=values.join('\n');
  if(text.length>200000)throw Error('原文超过 20 万字符，请分批导入。');
  return {format:'text',inputPath:'table',text,count:values.length};
}
