import {escape as h,icon,options} from '../common.js';
import {button,modeText} from './views.js';
import {purposes} from './batch-report.js';

const checked=v=>v?'checked':'';
const file=(id,title)=>`<input type="file" id="lc-auto-${id}" hidden accept=".xlsx,.csv,.tsv,.txt" aria-label="${title}">
  ${button('autoFile',title,'import','lc-line','data-for="'+id+'"')}`;
function blanks(){
  return `<details class="lc-auto-templates">
    <summary>空白模板 · V1.0</summary>
    ${['questions','answers'].map((kind,i)=>`<div class="lc-lineup">
      <strong>${i?'答案 · 12 列':'题目 · 2 列'}</strong>
      ${['xlsx','csv'].map(f=>button('blank',f==='xlsx'?'Excel':'CSV','import','lc-line',
        'data-kind="'+kind+'" data-format="'+f+'"')).join('')}
      ${button('header','复制表头','','link','data-kind="'+kind+'"')}
    </div>`).join('')}
    <div id="lc-clipboard" hidden></div>
  </details>`;
}
const description={
  learn:'全部题目用于学习。作答后再粘贴整批答案，核对审核范围。',
  split:'先锁定分组，再作答。验证与最终盲测题不会写入知识。',
  eval:'锁定当前知识版本，比较关闭和启用增强的结果。全程只读。'
};
function purpose(d){
  return `<div class="lc-auto-purpose"><label>用途
    <select id="lc-auto-purpose">${options(Object.entries(purposes),d.purpose)}</select></label>
    <span class="lc-muted">${h(description[d.purpose])}</span></div>
    ${d.purpose==='split'?`<div class="lc-auto-split">
      <div class="lc-lineup">
        <label>分组方式<select id="lc-auto-kind">${options([['manual','手动指定题号'],['auto','自动分组划分']],d.kind)}</select></label>
        ${d.kind==='auto'?`<label>验证集（%）<input type="number" min="0" max="99" id="lc-auto-validationPercent" value="${h(d.validationPercent)}"></label>
        <label>盲测集（%）<input type="number" min="1" max="99" id="lc-auto-testPercent" value="${h(d.testPercent)}"></label>
        <label>分组种子<input id="lc-auto-seed" maxlength="80" value="${h(d.seed)}"></label>`:`
        <label class="lc-grow">验证集题号（可选）<textarea id="lc-auto-validationIds" rows="2" placeholder="每行一个题号">${h(d.validationIds)}</textarea></label>
        <label class="lc-grow">最终盲测题号<textarea id="lc-auto-testIds" rows="2" placeholder="每行一个题号">${h(d.testIds)}</textarea></label>`}
      </div>
      <p class="lc-muted">${d.kind==='auto'?'其余比例用于学习。同源工序归入同组，实际比例可能调整。':'未指定的题目全部用于学习。同源工序请放在同一组。'}</p>
    </div>`:''}`;
}
function settings(d){
  return `<details class="lc-auto-settings" ${d.settings?'open':''}>
    <summary>高级设置 <span class="lc-muted" id="lc-auto-config">${h(modeText(d.mode))}</span></summary>
    <div class="lc-lineup">
      <label>作答方式<select id="lc-auto-mode">${options([['local','词库与规则']],d.mode)}</select></label>
      <label>题目来源<select id="lc-auto-sourceType">${options([['synthetic','合成测试'],['production','实际生产']],d.sourceType)}</select></label>
      ${d.purpose==='split'?`<label class="lc-agree"><input type="checkbox" id="lc-auto-toggle" ${checked(d.toggle)}>附加增强开关对照</label>`:''}
    </div>
    <p class="lc-muted">自动学习只积累本机知识，不训练模型权重，不修改正式规则。任务默认不共享。</p>
  </details>`;
}
export function preview(result,answer){
  if(!result)return '';
  if(result.error)return `<div class="lc-caution">${h(result.error)}
    ${result.plain?`<p>尚未确定题目边界，请确认如何编号。</p><div class="lc-tools">
    ${button('autoOne','整段作为一道题','','lc-line')}${button('autoLines','确认每行一道题','','lc-line')}</div>`:''}</div>`;
  const values=answer?[
    ['匹配',result.matched+' 题'],['答案单元',result.total],['缺答',result.missing+' 题'],
    ['异常',result.errors],['无对应题号',result.orphans+' 行'],['重复单元',result.duplicates+' 行']
  ]:[['有效',result.valid+' / '+result.total+' 题'],['重复题号',result.duplicates],['空题',result.empty],
    ['疑似泄题',result.leaking],['错误',result.errors]];
  return `<div class="lc-auto-counts">${values.map(([label,v])=>'<span>'+h(label)+' <b>'+h(v)+'</b></span>').join('')}</div>
    ${answer?`<div class="lc-muted">本次审核 ${result.reviewed} 题，学习 ${result.toLearn} 题，评估 ${result.toScore} 题。另有 ${result.pending} 个单元留待核对。</div>`:''}
    ${answer&&result.revised?`<p class="lc-caution">涉及 ${result.revised} 题已有审核答案。重新提交会按单元 ID 修订，撤回被替换内容的旧证据。</p>`:''}
    ${result.issues?.length?`<details class="lc-auto-notes" open><summary>检查结果 · ${result.errors} 项错误，${result.warnings} 项提醒</summary>
      <p>${answer?'仅提交可配对且已审核的范围，异常内容留在本机核对。':'请在上方修正错误行后开始作答。'}${result.errors+result.warnings>20?'先列出前 20 项。':''}</p>
      ${result.issues.map(i=>`<div class="lc-heading"><span>${h(i.message)}</span>
        ${Number.isFinite(i.line)?button('autoLocate','定位原行','','link','data-line="'+i.line+'"'):''}</div>`).join('')}
    </details>`:''}`;
}
function review(d){
  return `<div class="lc-auto-review">
    <div class="lc-heading">
      <label class="lc-agree"><input type="checkbox" id="lc-auto-reviewed" ${checked(d.reviewed)}>
        我已人工审核所选范围内的全部答案单元</label>
      <select id="lc-auto-scope" aria-label="审核范围">
        ${options([['all','本次全部匹配题目'],['some','仅指定题号']],d.scope)}</select>
    </div>
    ${d.scope==='some'?`<label>审核题号<textarea id="lc-auto-reviewIds" rows="3" placeholder="每行一个完整题号，保留前导零">${h(d.reviewIds)}</textarea></label>`:''}
    <p class="lc-muted" id="lc-auto-review-note">${h(reviewNote(d))}</p>
  </div>`;
}
export function reviewNote(d){
  if(!d.reviewed)return '未确认的答案仅存入本机待审，不计入成绩或可信知识。';
  const batch=d.files?'所选文件中':'本次输入中';
  return batch+(d.scope==='some'?'清单内':'全部')+'匹配题目的每个单元都将标记为已审核。'+
    (d.scope==='some'?'其余答案留在本机待审。':'');
}
export function submitLabel(d,answer){
  if(!answer)return d.files?'一键运行':'开始整批作答';
  return d.reviewed?(d.purpose==='eval'||d.scoreOnly?'自动判题并评估':'自动判题并学习'):'保存到本机待审';
}
export function form(d,task){
  const answer=!!task;
  const title=answer?(d.editPending?'核对待审答案':d.replace?'修订本题答案':'粘贴本批答案'):'粘贴整批题目';
  const placeholder=answer?'从 Excel 复制 12 列答案，保留空字段。题号可以乱序，同题单元请按 U01、U02 排列。':
    '从 Excel 复制「题号、题目」两列。每行一道工序，同一单元格内可换行。';
  const filename=answer?d.answerFile?.name:d.questionFile?.name;
  return `<section class="lc-sheet lc-flow">
    <form id="lc-auto-entry" autocomplete="off">
      ${!answer?purpose(d):''}
      <div class="lc-heading">
        <h3>${h(d.files?'选择两份本地文件':title)}</h3>
        <div class="lc-tools">
          ${!answer?button('autoFiles',d.files?'改用两次粘贴':'两份文件 · 一键运行','attach'):''}
          ${!d.files?file(answer?'a':'q',answer?'导入答案':'导入题目'):''}
          ${answer?button('autoClose','收起输入'):''}
        </div>
      </div>
      ${d.files?`<div class="lc-auto-files">
        <div>${file('q','选择题目文件')}<span>${h(d.questionFile?.name||'Excel 或 CSV')}</span></div>
        <div>${file('a','选择答案文件')}<span>${h(d.answerFile?.name||'首答冻结后才读取')}</span></div></div>
        <div class="lc-muted">首答冻结前仅保留答案文件的临时引用。多次失败的题目自动锁定并排除。刷新后如丢失权限，只需重选答案文件。</div>`:''}
      <div class="lc-input" ${d.files&&!d.questionFile?'hidden':''}>
        <textarea id="lc-auto-text" spellcheck="false" autocapitalize="off" aria-label="${h(title)}" aria-describedby="lc-auto-preview"
          rows="${answer?5:d.files?3:6}" placeholder="${h(placeholder)}"></textarea>
        <div class="lc-input-info"><span class="lc-muted" id="lc-auto-filename">${h(filename||'Excel · CSV · 制表符文本')}</span>
          ${button('autoPreview','预览并检查','table')}</div>
      </div>
      <div id="lc-auto-preview" role="status" tabindex="-1">${preview(d.preview,answer)}</div>
      ${d.editPending?'<p class="lc-caution">这里列出全部待审内容。提交时只保留编辑框中的行，请勿删除仍需核对的单元。</p>':''}
      ${answer&&d.replace?'<p class="lc-caution">本次将替换指定题目的全部单元。保留原首答与对照预测。</p>':''}
      ${answer||d.files?review(d):''}
      <div class="lc-heading lc-auto-bottom">
        <div class="lc-auto-more">${blanks()}${answer?'':settings(d)}</div>
        <button class="primary" id="lc-auto-submit" type="submit">${icon(answer?'audit':'convert')}<span>${h(submitLabel(d,answer))}</span></button>
      </div>
    </form>
  </section>`;
}
