// Daily exports use the visible worksheet, including edits and estimates.
// They do not construct or validate official question-bank answer records.
import {state} from './common.js';

// Keep the legacy CSV header names and order (src/mtm/export.py).
const columns = {
  station:'工站',groupId:'大步骤编号',stepId:'子步骤编号',timestamp:'时间戳',hand:'手别',
  sourceText:'原始动作描述',standardDescription:'MTM 标准动作描述',actionFamily:'动作类别',
  code:'显示代码（含候选）',candidateCode:'暂定候选代码',finalCode:'最终代码',eligible:'可计入',
  outputState:'候选状态',reasonKind:'判断类别',nextAction:'处理建议',counts:'件数与执行依据',
  reviewLevel:'审核状态',reviewStatus:'审核明细',unitTMU:'单位 TMU',totalTMU:'折算 TMU（含候选）',
  estimatedSeconds:'预估工时（秒，含已确认）',confirmedSeconds:'正式工时（秒）',
  quantity:'数量',frequency:'频率',verification:'待核实参数与条件',factors:'参数及来源',
  semanticStatus:'语义核对',parameterStatus:'参数核对',ruleIdsText:'适用规则',
  conditions:'条件备选（不计时）',objectId:'物料编号',eventIds:'事件编号',decision:'计码边界',
  mergeReason:'拆合依据',modelRelations:'AI 关系建议及审核',physicalEvents:'物理变化与动作证据',
  parallelGroup:'并行组',estimateStatus:'工序预估范围',ruleVersion:'规则版本'
};
const widths = {station:21,sourceText:47,standardDescription:44,nextAction:42,counts:32,
  code:24,totalTMU:25,estimatedSeconds:30,confirmedSeconds:20,verification:44,factors:54,
  ruleIdsText:24,conditions:35,eventIds:27,mergeReason:36,modelRelations:28,physicalEvents:46};
const keys=Object.keys(columns);
function values(row){
  const a=row.input||{},unit=row.codingUnit||{},audit=row.audit||{};
  const confirmed=!!(row.eligible&&row.finalCode&&!a.noCount);
  const code=row.code||row.candidateCode||row.finalCode||'';
  const factors={...row.parameters,数量:row.quantity,频率:row.frequency};
  const fields={...row,code,eligible:confirmed?'True':'False',
    finalCode:confirmed?row.finalCode:'',candidateCode:confirmed?'':code,
    confirmedSeconds:confirmed?row.confirmedSeconds:null,
    verification:confirmed?'':[...new Set([row.reviewReason,...(row.judgment?.questions||[]),
      ...(row.assumptions||[])].filter(Boolean))].join('；'),
    factors:Object.entries(factors).filter(([,v])=>v!=null).map(([k,v])=>
      k+'='+v+'（'+(row.parameterSources?.[k]||'未定')+'）').join('；'),
    semanticStatus:audit.semanticStatus,parameterStatus:audit.parameterStatus,
    ruleIdsText:(row.ruleIds||[]).join(' / '),
    conditions:(row.alternatives||[]).map(x=>[x.code,x.condition].filter(Boolean).join(' ')).join(' / '),
    objectId:a.objectId,eventIds:(row.semanticActionIds||[]).join(' '),
    decision:row.memory?'历史纠正':row.input?.manualFields?.length?'人工修改':unit.decision,
    mergeReason:[row.builtin?.id,unit.basis].filter(Boolean).join(' · '),modelRelations:unit.relations,
    physicalEvents:unit.physicalEvents??row.industrial?.map(e=>[e.originalVerb,e.objectName,e.quote]),
    estimateStatus:state.timing?.incomplete?'不完整预估':'已覆盖计码行',
    ruleVersion:row.ruleVersion||state.version||state.config?.rules?.版本};
  return keys.map(k=>{
    const v=fields[k];
    if(v==null)return '';
    return typeof v==='object'?JSON.stringify(v):v;
  });
}

function csvCell(value){
  let s=String(value);
  // Prevent spreadsheet formula interpretation, including after hidden space.
  if(typeof value==='string' && /^[\s\p{Cc}\p{Cf}]*[=+\-@＝＋－＠]/u.test(s))s="'"+s;
  return /[",\r\n]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s;
}

function jsonBlob(){
  // Select only worksheet information. Never serialize the settings object,
  // providers, request headers or the local history/correction databases.
  const d=state.analysis?.diagnostics||{};
  const data={schema:'mtm-converter/1',dailyVersion:'2.0',
    ruleVersion:state.version||state.config?.rules?.版本,bpsVersion:state.bpsVersion,
    defaults:state.config?.defaults,timing:state.timing,rows:state.rows,
    segments:state.segments,sourceMap:state.sourceMap||null,
    semanticActions:state.events||[],matches:state.matches||{},unmatchedSpans:state.unmatchedSpans||{},
    objects:state.objects||{},objectStates:state.objectStates||{},excluded:state.excluded||[],
    unmapped:(state.unlinked||[]).map(e=>e.actionId),warnings:state.warnings||[],
    analysis:d,analysisIncomplete:!!(d.cancelled||d.failedIds?.length),failedIds:d.failedIds||[]};
  const sensitive=/^(?:api[_-]?key|secret|token|accessToken|password|authorization|credentials|headers|baseUrl|endpoint|provider|config|knowledge|corrections|modelConfig|profiles|learning|memory|correctionAnchor)$/i;
  return new Blob([JSON.stringify(data,(k,v)=>sensitive.test(k)?undefined:v)],
    {type:'application/json;charset=utf-8'});
}

// Keep the complete cell content, even when one source passage exceeds
// Excel's limit. Additional columns are needed only on unusually long rows.
function excelTable(rows){
  const headers=Object.values(columns),sizes=keys.map(k=>widths[k]||18);
  const overflow=new Map();
  for(const row of rows){
    for(let i=0;i<keys.length;i++){
      if(typeof row[i]!=='string')continue;
      let text=row[i].replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g,'\uFFFD');
      let target=i,part=1;
      while(text.length>32767){
        const cut=/[\uD800-\uDBFF]/.test(text[32766])?32766:32767;
        row[target]=text.slice(0,cut);
        text=text.slice(cut);
        const name=headers[i]+'（续 '+(++part)+'）';
        if(!overflow.has(name)){
          overflow.set(name,headers.length);
          headers.push(name);
          sizes.push(52);
        }
        target=overflow.get(name);
      }
      row[target]=text;
    }
  }
  if(overflow.size)for(const row of rows)for(let i=keys.length;i<headers.length;i++)row[i]??='';
  return [headers,sizes,rows];
}

export async function dailyBlob(format){
  if(format==='json')return jsonBlob();
  const rows=state.rows.map(values);
  if(format==='csv'){
    const lines=[Object.values(columns),...rows].map(row=>row.map(csvCell).join(','));
    return new Blob(['\uFEFF',lines.join('\r\n'),'\r\n'],{type:'text/csv;charset=utf-8'});
  }
  if(format==='xlsx'){
    const {dailyWorkbook}=await import('./bank/protocol.mjs');
    return dailyWorkbook(...excelTable(rows));
  }
  throw new Error('请选择 Excel、CSV 或 JSON 格式。');
}
