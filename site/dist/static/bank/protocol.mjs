import {SAX,inflateXlsx} from './office.mjs';
// V1.0 的交换列是唯一序列化边界。源行、告警、界面状态始终留在内存。
const COL = {
  q:['题号','题目'],
  a:['题号','单元ID','代码','数量','状态','片段列表','证据','标准动作','频率','参数','参数来源','审核备注']
};
const NAME={q:'题目',a:'答案',data:'原文'}, STEM={q:'01-题目',a:'02-答案'};
const STATES=['独立','合并','不独立计码','待核实','否定','并行','已确定','默认候选','条件候选','已阻断'];
const SOURCES=['原文明示','上下文推断','人工确认','工站配置','物料配置','设备配置','默认参数','专业规则'];
const CODES=new Set('AA AB AC AD AE AF AG AH AJ AK AL AM AN PA PB PC HA HB HC BA BB ZA ZB ZC'.split(' ').flatMap(b=>[1,2,3].map(d=>b+d)).concat(['ZD','KA','KB','KC','VA']));
const ENUM={
  '重量档':['轻','中','重'],'距离档':[1,2,3],'抓取':['容易','困难','满手'],'放置':['大约','松弛','紧密'],
  'B类型':['单一','组合'],'类型':['单一','组合','一个动作','动作次序','移回和一个动作','固定或松开','行走或符合条件的转身及台阶','弯腰、蹲下或跪下含直起','坐下和站起','独立视力控制'],
  '难搬':[true,false]
};
const RANGES={'重量kg':[0,22],'距离cm':[0,80]};
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const blank=v=>!String(v??'').trim();
const isNum=(k,i)=>k==='a'&&(i===3||i===8);
const ph=v=>/^(?:-|—|未知|n\/a|null)$/i.test(String(v).trim());
const nl=v=>String(v).replace(/\r\n?/g,'\n');
function fail(msg){throw new Error(msg)}
function locate(k,r,id,u){
  const head=NAME[k]+(typeof r==='number'?'原始第 '+r+' 行':r?' · '+r:'文件');
  return head+' · '+(blank(id)?'题号未取得':id)+(k==='a'?' · '+(blank(u)?'单元ID未取得':u):'');
}
function nameOf(k,fmt,tpl=false){return STEM[k]+(tpl?'_空白模板':'')+'.'+fmt}
function rec(k,x,line,flags=[]){return {k,x:x.map(v=>v==null?'':String(v)),line,flags}}
const exactHead=(x,h)=>x.length===h.length&&h.every((s,i)=>s===x[i]);
function tabular(k,rows,allowNoHeader=false){
  const h=COL[k], first=rows[0];
  if(!first)fail(NAME[k]+'文件缺少第一行表头。');
  const has=exactHead(first.x,h);
  if(!has&&(!allowNoHeader||first.x[0]==='题号'||first.x.includes('单元ID')||first.x.includes('题目')||first.x.includes('标准动作')))
    fail(NAME[k]+'原始第 1 行表头不符，应严格按顺序填写「'+h.join('、')+'」。');
  const out=has?rows.slice(1):rows;
  for(const r of out){
    if(r.x.length!==h.length)fail(locate(k,r.line,r.x[0],r.x[1])+'，应有 '+h.length+' 列，实际 '+r.x.length+' 列。空字段也要保留。');
  }
  return out;
}
// 严格 CSV 与 Excel 剪贴板 TSV 分开解析，保留被双引号包围的换行与前后空格。
function readText(k,raw,paste=false){
  const s=raw.replace(/^\uFEFF/,'');
  if(!s.length)fail('内容为空，请先选择文件或粘贴表格。');
  let delim=',';
  if(paste) {
    let quoted=false;
    for(let j=0;j<s.length;j++){
      const c=s[j];
      if(c==='"') {if(quoted&&s[j+1]==='"'){j++;continue}quoted=!quoted}
      else if(!quoted&&c==='\t'){delim='\t';break}
      else if(!quoted&&(c===','||c==='\r'||c==='\n'))break;
    }
  }
  const rows=[];let a=[],pos=0,line=1,start=1;
  function bad(why){fail(locate(k,start,a[0],a[1])+'，第 '+(a.length+1)+' 列'+(line!==start?'（文本第 '+line+' 行）':'')+'，'+why)}
  function newline(){
    const d=s[pos++];line++;
    if(d==='\r'&&s[pos]==='\n'){pos++;return '\r\n'}
    return d;
  }
  for(;;){
    let val='';
    if(s[pos]==='"'){
      pos++;let ended=false;
      while(pos<s.length){
        let c=s[pos];
        if(c==='"'){
          pos++;
          if(s[pos]==='"'){val+='"';pos++;continue}
          ended=true;break;
        }
        if(c==='\n'||c==='\r')val+=newline();
        else {val+=c;pos++}
      }
      if(!ended)bad('引号没有闭合。');
      if(pos<s.length&&![delim,'\n','\r'].includes(s[pos]))bad('结束引号后应为分隔符或换行。');
    }else{
      if(!paste)bad('CSV 每个字段都要用英文双引号包围，空白字段也要写一对引号。');
      const i=pos;
      while(pos<s.length&&![delim,'\n','\r'].includes(s[pos])){
        if(delim===','&&s[pos]==='"')bad('CSV 字段内的双引号需转义。');
        pos++;
      }
      val=s.slice(i,pos);
    }
    a.push(val);
    if(pos<s.length&&s[pos]===delim){pos++;continue}
    rows.push(rec(k,a,start));a=[];
    if(pos>=s.length)break;
    newline();start=line;
    if(pos>=s.length)break;
  }
  return k==='data'?rows:tabular(k,rows,paste&&delim==='\t');
}
function asCsv(k,rows,bom=true){
  const enc=x=>x.map(v=>'"'+String(v).replace(/"/g,'""')+'"').join(',');
  return (bom?'\uFEFF':'')+[enc(COL[k]),...rows.map(r=>enc(r.x))].join('\r\n')+'\r\n';
}
function decimal(s){
  // 不替换缺项。科学记数法只作为数字接受，数值往返不丢精度。
  if(!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?$/.test(s)||!Number.isFinite(Number(s)))return false;
  const canonical=t=>{
    const [ab,exp='0']=t.toLowerCase().replace(/^[+-]/,'').split('e');
    const digits=ab.replace('.','').replace(/^0+/,'');
    const exact=digits.replace(/0+$/,'');
    if(!exact)return '0';
    return (t.startsWith('-')?'-':'')+exact+'e'+(Number(exp)-(ab.split('.')[1]||'').length+digits.length-exact.length);
  };
  return canonical(s)===canonical(String(Number(s)));
}
const leakRegex=new RegExp('(?:^|[^A-Z0-9])('+Array.from(CODES).join('|')+')(?=$|[^A-Z0-9]|X[0-9])','i');
function leakage(v){
  let t=String(v).normalize('NFKC').replace(/[\u200b-\u200f\u2060\ufeff]/g,'');
  let m=t.match(leakRegex);
  if(m)return '疑似含 MTM-UAS 代码「'+m[1]+'」';
  if(/(?:标准答案|参考答案|答案解析|判定依据|[选编判]码依据|解题提示|选码提示|标准动作|计码单元|不独立计码|默认候选|条件候选|MTM[\s-]*(?:UAS)?\s*(?:代码|编码)|expectedUnits|expectedCode|[“"](?:代码|参数来源|审核备注|codes|standardAction|answer)[”"]\s*:|(?:代码|答案|提示|依据|频率|放置精度|重量档|距离档|抓取难度|状态|参数(?:来源)?|证据|片段列表|单元ID|审核备注)\s*[:=])/i.test(t))return '疑似含答案字段、选码依据或解题提示';
  return '';
}
function jsonField(value,name,error){
  if(!value)return null;
  let obj;
  try{obj=JSON.parse(value)}catch{error(name+'不是合法 JSON，请检查引号、逗号和括号。');return null}
  if(obj===null||typeof obj!=='object'||Array.isArray(obj)){error(name+'必须为 JSON 对象。');return null}
  if(!Object.keys(obj).length){error(name+'没有有效内容时请留空。');return null}
  // 参数及来源都只允许平面键值，检出 JSON.parse 会默默覆盖的同名键。
  const keys=new Set();
  for(const m of value.matchAll(/("(?:[^"\\]|\\.)*")\s*:/g)){
    let key;try{key=JSON.parse(m[1])}catch{continue}
    if(keys.has(key))error(name+'中键名「'+key+'」重复。');
    keys.add(key);
  }
  return obj;
}
function parameters(x,error,warn){
  const p=jsonField(x[9],'参数',error),s=jsonField(x[10],'参数来源',error);
  if(p)for(const [key,v] of Object.entries(p)){
    if(own(ENUM,key)){
      if(!ENUM[key].includes(v))error('参数「'+key+'」的类型或取值不符。可用值为 '+ENUM[key].map(n=>JSON.stringify(n)).join('、')+'。');
    }else if(own(RANGES,key)){
      const [lo,hi]=RANGES[key];
      if(typeof v!=='number'||!Number.isFinite(v)||v<lo||v>hi)error('参数「'+key+'」应为 '+lo+' 至 '+hi+' 之间的数字。');
    }else error('参数「'+key+'」不在当前正式参数表中，请核对规则库，缺少依据时省略。');
  }
  if(s)for(const [key,v] of Object.entries(s)){
    if(!p||!own(p,key))error('参数来源「'+key+'」没有对应的参数。');
    if(typeof v!=='string'||blank(v)||ph(v))error('参数来源「'+key+'」应为有效的来源文字。');
    else if(!SOURCES.includes(v))warn('请核对「'+key+'」的来源名称，建议使用协议推荐用语。');
    else if(v==='默认参数'&&x[2])warn('含默认参数，请核实代码是否已另行确认。');
  }
}
function inspect(qs,as){
  const problems=[],byRow=new Map(),qmap=new Map(),amap=new Map(),seq=new Map(),seen=new Map();
  const push=(r,msg,level='error')=>{
    const item={r,msg,level};
    problems.push(item);
    if(!byRow.has(r))byRow.set(r,[]);
    byRow.get(r).push(item);
  };
  function common(r){
    for(const m of r.flags)push(r,m.msg);
    r.x.forEach((v,i)=>{
      const title=COL[r.k][i];
      if(v&&(blank(v)||ph(v)))push(r,title+'含占位内容，请填写有效值或真正留空。');
      if(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/.test(v))push(r,title+'含无法写入 Excel 的控制字符。');
      if(v.length>32767)push(r,title+'超过 Excel 单元格的 32767 字符限制，请核实原始文件。');
      if(!isNum(r.k,i)&&/^[\s\uFEFF]*[=+@-]/u.test(v))push(r,title+'开头可能被表格软件解析成公式，请核对或优先用 XLSX。','csv');
    });
    if(blank(r.x[0]))push(r,'题号必填。');
    else if(r.x[0].trim()!==r.x[0]||/[\t\r\n]/.test(r.x[0]))push(r,'题号含首尾空白、制表符或换行，不能可靠配对。');
  }
  function group(m,id,r){if(!m.has(id))m.set(id,[]);m.get(id).push(r)}
  for(const r of qs){
    common(r);
    const [id,t]=r.x;
    if(!blank(id))group(qmap,id,r);
    if(blank(t))push(r,'题目必填，请保留完整原文。');
    for(const [field,v] of [['题目',t],['题号',id]]){
      const reason=leakage(v);
      if(reason)push(r,field+reason+'，请排除泄题内容。');
    }
  }
  for(const [id,qr] of qmap)if(qr.length>1)for(const r of qr)push(r,'题号重复，共 '+qr.length+' 行。请对照原始编号修正。');
  let orphans=0;
  for(const r of as){
    common(r);
    const x=r.x,[id,u,c,n,st,seg,evidence,act,freq]=x;
    const err=m=>push(r,m),warn=m=>push(r,m,'warn');
    if(!blank(id))group(amap,id,r);
    const q=qmap.get(id);
    if(!q){orphans++;err('找不到相同题号的题目。')}
    else if(q.length!==1)err('题号对应多条题目，无法唯一定位。');
    const ord=(seq.get(id)||0)+1;seq.set(id,ord);
    const want='U'+String(ord).padStart(2,'0');
    if(!u)err('单元ID必填，本单元应为 '+want+'。');
    else {
      if(u!==want)err('按本题实际操作顺序，此处单元ID应为 '+want+'。');
      const rk=JSON.stringify([id,u]);
      if(seen.has(rk)){
        const first=seen.get(rk);
        if(!first.reported){push(first.r,'同题单元ID重复，另见第 '+r.line+' 行。');first.reported=true}
        err('同题单元ID重复，首次出现于第 '+first.r.line+' 行。');
      }else seen.set(rk,{r});
    }
    if(!STATES.includes(st))err(st?'状态不属于协议规定的 10 项。':'状态必填。');
    if(c&&!CODES.has(c))err('代码必须是 77 项白名单中的一个完整主代码，不得带数量或说明。');
    if(!c&&['独立','已确定'].includes(st))err('正常独立计码必须填写已确定的主代码。');
    if(!c&&['合并','并行'].includes(st))warn('请核实该单元是否独立计码，正式计码需补齐代码。');
    if(CODES.has(c)&&['默认候选','条件候选','待核实','已阻断','否定','不独立计码'].includes(st))err('当前状态没有正式独立计码，请留空代码，候选依据可写入审核备注。');
    if(seg&&!/^s[1-9]\d*(?:\|s[1-9]\d*)*$/.test(seg))err('片段列表应为小写 s 和正整数，多片段用英文竖线分隔。未获实际分段请留空。');
    if(seg&&new Set(seg.split('|')).size!==seg.split('|').length)warn('片段列表包含重复编号，请对照实际分段。');
    for(const [title,v] of [['数量',n],['频率',freq]]){
      if(v!==''&&(!decimal(v)||Number(v)<0))err(title+'应为可准确保存的非负数字，不能含单位、百分号或文字。未知时留空。');
    }
    if(blank(evidence))err('证据必填，应逐字引用题目原文。');
    else if(q?.length===1){
      const src=nl(q[0].x[1]),quote=nl(evidence);
      if(!src.includes(quote)){
        const lines=quote.split('\n');let p=0;
        const ordered=lines.length>1&&lines.every(t=>{if(blank(t))return false;const j=src.indexOf(t,p);if(j<0)return false;p=j+t.length;return true});
        if(ordered)warn('各行证据可以在原文中依次定位，但并不连续，请人工核实多片段引用。');
        else err('证据不能在本题原文中逐字定位，请核对顺序、用字、空格及标点。');
      }
    }
    if(blank(act))err('标准动作必填。');
    parameters(x,err,warn);
  }
  let missing=0,matched=0;
  for(const [id,qr] of qmap)if(!amap.has(id)){missing++;push(qr[0],'尚无对应答案。题目可先单独导出。','missing')}else if(qr.length===1)matched++;
  const errors=problems.filter(p=>p.level==='error');
  return {problems,errors,byRow,qmap,amap,missing,matched,orphans};
}
// 仅写入本协议规定的单工作表，导出时重新生成所有部件。
const utf8=new TextEncoder();
const XML='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
const SS='http://schemas.openxmlformats.org/spreadsheetml/2006/main';
const RS='http://schemas.openxmlformats.org/officeDocument/2006/relationships';
const RP='http://schemas.openxmlformats.org/package/2006/relationships';
const FILETYPE='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
const crcTable=Array.from({length:256},(_,i)=>{for(let n=0;n<8;n++)i=(i&1)?(0xedb88320^(i>>>1)):i>>>1;return i>>>0});
function crc(b){let s=-1;for(const i of b)s=(s>>>8)^crcTable[(s^i)&255];return (s^-1)>>>0}
function pack(parts){
  const files=[],dirs=[];let offset=0,sz=0;
  for(const [path,str] of Object.entries(parts)){
    const data=utf8.encode(str),file=utf8.encode(path),len=data.length,sum=crc(data);
    const local=new Uint8Array(30+file.length),v=new DataView(local.buffer);
    v.setUint32(0,0x04034b50,true);v.setUint16(4,20,true);v.setUint16(6,2048,true);
    v.setUint16(12,33,true);v.setUint32(14,sum,true);v.setUint32(18,len,true);v.setUint32(22,len,true);
    v.setUint16(26,file.length,true);local.set(file,30);
    const dir=new Uint8Array(46+file.length),d=new DataView(dir.buffer);
    d.setUint32(0,0x02014b50,true);d.setUint16(4,20,true);dir.set(local.subarray(4,30),6);
    d.setUint32(42,offset,true);dir.set(file,46);
    files.push(local,data);dirs.push(dir);offset+=local.length+len;sz+=dir.length;
  }
  const end=new Uint8Array(22),e=new DataView(end.buffer);
  e.setUint32(0,0x06054b50,true);e.setUint16(8,dirs.length,true);e.setUint16(10,dirs.length,true);
  e.setUint32(12,sz,true);e.setUint32(16,offset,true);
  return new Blob([...files,...dirs,end],{type:FILETYPE});
}
const xmlText=s=>String(s).replace(/_(?=x[a-fA-F0-9]{4}_)/gi,'_x005F_').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\r/g,'&#13;');
const letter=i=>(i>=26?letter(Math.floor(i/26)-1):'')+String.fromCharCode(65+i%26);
function xlsx(k,rows){
  if(rows.length>1048575)fail('超过 Excel 工作表行数上限。');
  const h=COL[k],widths=k==='q'?[18,98]:[17,13,12,11,17,23,50,50,11,35,39,44];
  const accent=k==='q'?'FF144C76':'FF006C60';
  return worksheet(NAME[k],h,widths,accent,rows,i=>isNum(k,i),false);
}
// Reuse the OOXML writer only. No question/answer records or protocol rules
// participate in everyday exports, which may include provisional estimates.
export function dailyWorkbook(header,widths,rows){
  return worksheet('动作明细',header,widths,'FF005691',rows,()=>false,true);
}
function worksheet(title,h,widths,accent,rows,numeric,daily){
  const types=XML+'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'+
    [['workbook','sheet.main'],['worksheets/sheet1','worksheet'],['styles','styles']].map(([path,t])=>'<Override PartName="/xl/'+path+'.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.'+t+'+xml"/>').join('')+'</Types>';
  const rels=p=>XML+'<Relationships xmlns="'+RP+'">'+p.map(([t,d],i)=>'<Relationship Id="rId'+(i+1)+'" Type="'+RS+'/'+t+'" Target="'+d+'"/>').join('')+'</Relationships>';
  const book=XML+'<workbook xmlns="'+SS+'" xmlns:r="'+RS+'"><sheets><sheet name="'+title+'" sheetId="1" r:id="rId1"/></sheets></workbook>';
  const style=XML+'<styleSheet xmlns="'+SS+'"><numFmts count="1"><numFmt numFmtId="164" formatCode="0.00#############"/></numFmts><fonts count="2">'+
    '<font><sz val="11"/><color rgb="FF183749"/><name val="Microsoft YaHei"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Microsoft YaHei"/></font></fonts>'+
    '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="'+accent+'"/><bgColor indexed="64"/></patternFill></fill></fills>'+
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'+
    '<cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'+
    '<xf numFmtId="49" fontId="1" fillId="2" borderId="0" xfId="0" applyFill="1" applyFont="1" applyNumberFormat="1" applyAlignment="1"><alignment vertical="center" horizontal="center"/></xf>'+
    '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'+
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top" horizontal="right"/></xf><xf numFmtId="1" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top" horizontal="right"/></xf></cellXfs>'+
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>';
  const cols=widths.map((w,i)=>'<col min="'+(i+1)+'" max="'+(i+1)+'" width="'+w+'" customWidth="1" style="'+(numeric(i)?3:2)+'"/>').join('');
  const line=(x,no)=>'<row r="'+no+'"'+(no===1?' ht="27" customHeight="1"':'')+'>'+h.map((_,i)=>{
    const text=x[i],ref=letter(i)+no;
    if(text==='')return '';
    if(daily && typeof text==='number' && Number.isFinite(text))
      return '<c r="'+ref+'" s="'+(Number.isInteger(text)?4:3)+'" t="n"><v>'+text+'</v></c>';
    if(no>1&&numeric(i)){
      if(!decimal(text))fail('数量和频率只能填写数字。');
      return '<c r="'+ref+'" s="'+(Number.isInteger(Number(text))?4:3)+'" t="n"><v>'+text.replace(/^\+/,'')+'</v></c>';
    }
    return '<c r="'+ref+'" s="'+(no===1?1:2)+'" t="inlineStr"><is><t xml:space="preserve">'+xmlText(text)+'</t></is></c>';
  }).join('')+'</row>';
  const sheet=XML+'<worksheet xmlns="'+SS+'"><dimension ref="A1:'+letter(h.length-1)+(rows.length+1)+'"/><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/><selection pane="bottomLeft" activeCell="A2" sqref="A2"/></sheetView></sheetViews>'+
    '<sheetFormatPr defaultRowHeight="20"/><cols>'+cols+'</cols><sheetData>'+line(h,1)+rows.map((r,i)=>line(daily?r:r.x,i+2)).join('')+'</sheetData>'+
    (daily?'<autoFilter ref="A1:'+letter(h.length-1)+(rows.length+1)+'"/>':'')+'</worksheet>';
  return pack({'[Content_Types].xml':types,'_rels/.rels':rels([['officeDocument','xl/workbook.xml']]),'xl/workbook.xml':book,
    'xl/_rels/workbook.xml.rels':rels([['worksheet','worksheets/sheet1.xml'],['styles','styles.xml']]),'xl/styles.xml':style,'xl/worksheets/sheet1.xml':sheet});
}
function decode(b){
  try{return new TextDecoder('utf-8',{fatal:true}).decode(b)}catch{fail('无法按 UTF-8 解码，请检查文件编码。')}
}
async function archive(buf){
  const bytes=new Uint8Array(buf),v=new DataView(buf),end=bytes.length;
  const u16=i=>v.getUint16(i,true),u32=i=>v.getUint32(i,true);
  let e=end-22;
  for(;e>=Math.max(end-65557,0);e--)if(u32(e)===0x06054b50&&e+22+u16(e+20)===end)break;
  if(e<Math.max(end-65557,0)||u16(e+4)||u16(e+6))fail('无法识别 XLSX 包。请使用未加密的标准 .xlsx。');
  if(u16(e+20))fail('请移除压缩包注释后导入。');
  let pos=u32(e+16),sum=0;const map=new Map();
  for(let i=0;i<u16(e+10);i++){
    if(pos+46>e||u32(pos)!==0x02014b50)fail('XLSX 目录损坏。');
    const flag=u16(pos+8),comp=u16(pos+10),n=u32(pos+20),len=u32(pos+24),nameLen=u16(pos+28),p=u32(pos+42);
    const name=decode(bytes.subarray(pos+46,pos+46+nameLen));
    if((flag&1)||![0,8].includes(comp)||p+30>e||u32(p)!==0x04034b50)fail('XLSX 包含不支持的压缩方式或加密部件。');
    if(!name||name.includes('\\')||name.startsWith('/')||name.split('/').includes('..')||map.has(name)||u16(pos+32))fail('工作簿含异常路径、重复部件或注释。');
    if(/(?:^|\/)(?:vbaProject|vbaData|macrosheets|comments|threadedComments|drawings|media|embeddings|externalLinks|customXml|controls|activeX|chartsheets|pivotCache|queryTables|connections|calcChain|charts|dialogsheets|printerSettings)|\.vml$|^docProps\/custom\.xml/i.test(name)&&!/^xl\/printerSettings\//i.test(name))fail('请移除宏、对象、批注、外部链接或自定义属性后再导入。');
    const a=p+30+u16(p+26)+u16(p+28);
    if(a+n>e||decode(bytes.subarray(p+30,p+30+u16(p+26)))!==name)fail('XLSX 部件目录不一致。');
    sum+=len;
    if(sum>160*1024*1024)fail('该工作簿解压后过大，请清理非数据区域再导入。');
    map.set(name,{a,n,len,comp,crc:u32(pos+16)});
    pos+=46+nameLen+u16(pos+30)+u16(pos+32);
  }
  async function read(path){
    const part=map.get(path);if(!part)fail('缺少工作簿部件 '+path+'。');
    const {a,n,len,comp}=part;let data=bytes.subarray(a,a+n);
    if(comp===8)data=inflateXlsx(data,len);
    if(data.length!==len||crc(data)!==part.crc)fail('XLSX 部件完整性检查失败。');
    return decode(data);
  }
  return {map,read};
}
// 使用本文件内的 XML 解析器，不解析外部实体或任何公式。
const localName=n=>n.split(':').pop();
function tree(str){
  if(/<!DOCTYPE|<!ENTITY/i.test(str))fail('文件含不可接受的外部声明。');
  const root={children:[]},stack=[root],xml=SAX.parser(true,{strictEntities:true,trim:false,normalize:false});
  xml.onopentag=o=>{
    if(stack.length>128)fail('XML 嵌套过深。');
    const item={tag:localName(o.name),a:o.attributes,text:'',children:[]};
    stack[stack.length-1].children.push(item);stack.push(item);
  };
  xml.onclosetag=()=>{stack.pop()};
  xml.ontext=xml.oncdata=t=>{stack[stack.length-1].text+=t};
  xml.onerror=()=>fail('工作簿 XML 格式错误，请在 Excel 中核对后另存。');
  xml.write(nl(str)).close();
  if(root.children.length!==1)fail('工作簿 XML 根元素不唯一。');
  return root.children[0];
}
const children=(node,t)=>(node?.children||[]).filter(n=>n.tag===t);
const child=(node,t)=>node?.children.find(n=>n.tag===t);
function descendants(node,t,out=[]){
  for(const c of node.children){if(c.tag===t)out.push(c);descendants(c,t,out)}
  return out;
}
function rich(node){
  return (node?.children||[]).map(n=>n.tag==='t'?n.text:n.tag==='r'?child(n,'t')?.text||'':'').join('').replace(/_x([0-9a-f]{4})_/gi,(_,code)=>String.fromCharCode(parseInt(code,16)));
}
function colNo(s){let v=0;for(const c of s)v=26*v+(c.charCodeAt(0)-64);return v-1}
function visible(n){return !(/^(?:true|1)$/i.test(n.a.hidden||'')||n.a.width!=null&&+n.a.width===0||n.a.ht!=null&&+n.a.ht===0)}
function badFormats(styles){
  const custom=new Map(descendants(styles,'numFmt').map(n=>[+n.a.numFmtId,n.a.formatCode||'']));
  return children(child(styles,'cellXfs'),'xf').map(n=>{
    const id=Number(n.a.numFmtId||0),fmt=custom.get(id)||'';
    if(/^\s*;;;\s*$/.test(fmt))return '单元格内容被格式隐藏';
    if([9,10].includes(id)||/%/.test(fmt))return '请使用数值系数，不能使用百分比格式';
    if((id>=14&&id<=22)||(id>=27&&id<=36)||(id>=45&&id<=47)||(id>=50&&id<=58)||/[ymdhis]/i.test(fmt.replace(/"[^"]*"|\[[^\]]*\]|\\./g,'')))return '不能用日期或时间格式代替数值';
    return '';
  });
}
async function readXlsx(k,buffer){
  const z=await archive(buffer),paths=Array.from(z.map.keys()),read=async p=>tree(await z.read(p));
  if(!z.map.has('[Content_Types].xml')||!z.map.has('_rels/.rels'))fail('缺少 XLSX 文件结构。');
  if(/macroEnabled|vbaProject/i.test(await z.read('[Content_Types].xml')))fail('不允许带宏的工作簿。');
  const book=await read('xl/workbook.xml'),sheets=children(child(book,'sheets'),'sheet');
  if(sheets.length!==1||paths.filter(p=>/^xl\/worksheets\/[^/]+\.xml$/i.test(p)).length!==1)fail('每个文件只能包含一张工作表，包括隐藏工作表。');
  const sheet=sheets[0];
  const ordinary=k==='data';
  if(ordinary && /答案|审核|标准码|answers?/i.test(sheet.a.name||''))fail('检测到答案或审核表，请在学习中心提交。');
  if(!ordinary && sheet.a.name!==NAME[k])fail('工作表名必须为「'+NAME[k]+'」。');
  if((sheet.a.state||'visible')!=='visible'||descendants(book,'workbookView').some(n=>n.a.visibility&&n.a.visibility!=='visible'))fail('不允许隐藏工作表或工作簿。');
  if(descendants(book,'definedName').some(n=>!/^_xlnm\.(Print_Area|Print_Titles|_FilterDatabase)$/.test(n.a.name||'')))fail('工作簿包含自定义名称或公式，请清理后再导入。');
  const rel=await read('xl/_rels/workbook.xml.rels');
  if(rel.children.some(r=>r.a.TargetMode==='External'))fail('工作簿含外部引用。');
  const sid=Object.entries(sheet.a).find(([key])=>localName(key)==='id')?.[1];
  const target=rel.children.find(r=>r.a.Id===sid&&/\/worksheet$/.test(r.a.Type||''))?.a.Target;
  if(!target)fail('未找到指定工作表关系。');
  const path=(target.startsWith('/')?target.slice(1):'xl/'+target).replace(/\/\.\//g,'/');
  if(!/^xl\/worksheets\/[^/]+\.xml$/.test(path))fail('工作表路径不符合标准。');
  const ws=await read(path);
  if(ws.tag!=='worksheet'||!child(ws,'sheetData'))fail('缺少工作表数据。');
  for(const tag of ['mergeCells','drawing','legacyDrawing','picture','oleObjects','controls','hyperlinks','formula','dataValidations','conditionalFormatting']){
    if(descendants(ws,tag).length)fail('请移除合并单元格、链接、对象、额外校验规则或条件公式后导入。');
  }
  if(/^(1|true)$/i.test(child(ws,'sheetFormatPr')?.a.zeroHeight||''))fail('不允许默认隐藏行。');
  const badCol=descendants(ws,'col').find(n=>!visible(n));
  if(badCol)fail('工作表第 '+badCol.a.min+' 列被隐藏。');
  const strings=z.map.has('xl/sharedStrings.xml')?children(await read('xl/sharedStrings.xml'),'si').map(rich):[];
  const formats=z.map.has('xl/styles.xml')?badFormats(await read('xl/styles.xml')):[];
  if(k==='q')for(const path of ['docProps/core.xml','docProps/app.xml'])if(z.map.has(path)){
    const prop=await read(path);
    if(prop.children.some(n=>leakage(n.text)))fail('文件属性疑似含答案信息。请在 Excel 中清理文档属性。');
  }
  const used=new Set(),rows=[],h=ordinary?[]:COL[k];let prev=0,logical=0;
  for(const row of children(child(ws,'sheetData'),'row')){
    const ro=Number(row.a.r||prev+1);
    if(!Number.isSafeInteger(ro)||ro<=prev||ro>1048576)fail('工作表行号异常或不按顺序。');
    prev=ro;
    const x=h.map(()=>''),flags=[],visited=new Set();
    const issue=(i,msg)=>flags.push({i,msg:h[i]+'（'+letter(i)+ro+'）'+msg+'。'});
    let idx=-1,extra='';
    for(const cell of children(row,'c')){
      const coord=cell.a.r?.match(/^([A-Z]+)([1-9]\d*)$/);
      if(cell.a.r&&(!coord||Number(coord[2])!==ro))fail('工作表第 '+ro+' 行含不一致的单元格坐标。');
      idx=coord?colNo(coord[1]):idx+1;
      if(visited.has(idx))fail('第 '+ro+' 行单元格坐标重复。');
      visited.add(idx);
      const f=child(cell,'f'),val=child(cell,'v'),inline=child(cell,'is'),t=cell.a.t||'n';
      if(!val&&!inline&&!f)continue;
      if(ordinary){
        if(idx>=16384)fail('列号超出 Excel 范围。');
        if(idx>1023)fail('原文表列数过多，请仅保留动作相关列。');
        while(x.length<=idx)x.push('');
      }else if(idx>=h.length){extra=cell.a.r||String(idx+1);continue}
      if(f)fail(locate(k,ro,x[0],x[1])+'，'+letter(idx)+ro+' 不允许使用公式，请粘贴为值。');
      const v=val?.text??'';
      if(t==='s'){
        if(!/^\d+$/.test(v)||!own(strings,+v))fail('第 '+ro+' 行共享字符串索引无效。');
        x[idx]=strings[+v];used.add(+v);
      }else if(t==='inlineStr')x[idx]=rich(inline);
      else if(t==='str'||t==='n')x[idx]=v;
      else {x[idx]=v;issue(idx,'含布尔值、日期或错误类型，请核对');continue}
      if(x[idx]===''||ordinary)continue;
      const num=ro>1&&isNum(k,idx);
      if(num&&t!=='n')issue(idx,'在 XLSX 中必须为数值单元格，请转为数字或留空');
      if(!num&&t==='n')issue(idx,'应保存为文本，请核对前导零');
      const fmt=formats[Number(cell.a.s||0)];
      if(fmt&&(num||fmt.includes('隐藏')))issue(idx,fmt);
    }
    if(!visible(row))fail(locate(k,ro,x[0],x[1])+'，工作表中有隐藏行。');
    if(extra)fail(locate(k,ro,x[0],x[1])+'，出现协议之外的数据列 '+extra+'。');
    if(ordinary){if(x.some(v=>v.trim()))rows.push(rec(k,x,ro,flags));continue}
    if(ro===1&&flags.length)fail('表头格式错误。'+flags[0].msg);
    if(ro!==1&&!flags.length&&x.every(v=>v===''))continue;
    if(!logical&&ro!==1)fail('第 1 行必须是规定表头。');
    if(logical&&ro!==logical+1)fail(locate(k,logical+1,'','')+'，表格中间有空白整行，请删除。');
    logical=ro;
    rows.push(rec(k,x,ro,flags));
  }
  if(k==='q'&&strings.some((s,i)=>!used.has(i)&&s&&leakage(s)))fail('工作簿含未使用且疑似泄露答案的共享字符串，请先清理源文件。');
  return ordinary?rows:tabular(k,rows);
}
function makeFile(k,rows,fmt){
  return fmt==='xlsx'?xlsx(k,rows):new Blob([asCsv(k,rows)],{type:'text/csv;charset=utf-8'});
}

export {COL, rec, readText, readXlsx, inspect, locate, asCsv, makeFile, nameOf};
