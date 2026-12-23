// Ordinary input only enters the bank on a real header plus a matching record.
// A tab in a shift transcript is a pause, not an invitation to grade a question.
const label=v=>v.replace(/^"|"$/g,'').trim();
export const actionColumn=/^(?:原始动作描述|动作描述|原文|工序描述|原始动作|操作描述|工步描述|工序内容|作业内容|动作原文|动作内容|视频识别结果|sourceText|actionText|description|action description)$/i;
const review=/^(?:单元\s*ID|标准动作|标准动作描述|审核(?:备注|状态|结果|意见|答案|人)?|答案|参考答案|参考代码|标准答案|MTM[ -]?(?:UAS[ -]?)?(?:编码|代码)|参数来源|最终代码|代码|候选码|expectedUnits|reviewNote)$/i;
export function tableType(cells){
  const names=cells.map(label);
  if(names.some(c=>review.test(c)) ||
      names.length>=4 && /^U\d{2,}$/i.test(names[1]) ||
      names.length>=5 && names.includes('证据') && names.includes('频率'))return 'answer';
  if(names.length===2 && names[0]==='题号' && names[1]==='题目')return 'bank';
  if(names.includes('题号') || names.includes('题目') || names.includes('片段列表'))return 'broken';
  if(names.some(c=>actionColumn.test(c)))return 'table';
  return 'text';
}
export function sourceKind(value){
  const snippet=value.slice(0,65536).replace(/^\uFEFF/,'').trimStart();
  if(/^[\[{]/.test(snippet)){
    if(/"schema"\s*:\s*"mtm-converter\/1"/.test(snippet))return 'json';
    if(/"(?:expectedUnits|reviewedByUser|reviewNote|审核备注|答案)"\s*:|mtm-learning-answers\//i.test(snippet))return 'answer';
    if(/^(?:\{\s*"|\[\s*(?:\{|"|\]))/.test(snippet) && /"(?:schema|actions|segments|steps|rows|动作|text|动作描述|sourceText|原文|description)"\s*:/.test(snippet))return 'json';
    return 'text';
  }
  const [first='',next='']=snippet.split(/\r\n?|\n/,2);
  if(!/[\t,]/.test(first)){
    if(/^(?:题号|单元ID)[，；;| ]+/.test(first))return 'broken';
    return 'text';
  }
  const delimiter=first.includes('\t')?'\t':',';
  const type=tableType(first.split(delimiter));
  if(type==='bank' && (!next.includes(delimiter)||!next.split(delimiter)[0].trim()))return 'broken';
  if(type==='table' && !next.includes(delimiter))return 'text';
  return type;
}
export function protectSource(value){
  const type=sourceKind(value);
  if(type==='answer')throw Error('检测到答案或审核列。原文导入只接收动作描述，请在学习中心提交答案。');
  if(type==='broken')throw Error('题目表结构不完整。请检查「题号、题目」两列，或仅复制动作描述后选择自然语言。');
  return type;
}
export function bankPaste(value){
  return sourceKind(value)==='bank';
}
// Headerless rows are accepted only inside an explicitly selected bank workflow.
export function learningPaste(value){
  const type=sourceKind(value);
  if(type==='bank'||type==='answer'&&!/^\s*[\[{]/.test(value))return true;
  const cells=value.slice(0,65536).split(/\r?\n/,1)[0].split('\t');
  return !/^\s*[\[{]/.test(value) && (cells.length===2||cells.length===12);
}
