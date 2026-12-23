// Learning Center presentation. Imported strings are always escaped as text.
import {escape as h, icon, options} from '../common.js';

export const pageSize = 12;
const phases = {
  ready:'待开始', testing:'测试中', paused:'已暂停', tested:'待导入答案',
  grading:'判题中', graded:'已判题', learning:'学习中', done:'已完成'
};
const types = {synthetic:'合成测试',production:'实际生产',mixed:'多种来源'};
const statuses = {active:'已启用',candidate:'候选',quarantine:'已隔离',disabled:'已停用'};
const kinds = {case:'审核案例',lexical:'词义',role:'语义角色',state:'状态关系',boundary:'拆合条件',rule:'规则问题'};
const validation = {verified:'证据已核对',reference:'仅作审核参考',quarantine:'已隔离',insufficient:'标签不足',unmatched:'未对齐',runtime:'运行异常'};
const gradeClass = {正确:'ok',部分正确:'caution',错误:'danger',待核实:'caution'};
const label = (map,key) => Object.hasOwn(map,key) ? map[key] : '未标注';
const badge = (name,tone='') => `<span class="lc-tag ${tone}">${h(name)}</span>`;
const muted = words => `<span class="lc-muted">${h(words)}</span>`;
const text = value => {
  if (value == null || value==='') return '—';
  if (Array.isArray(value)) return value.length ? value.map(text).join('、') : '—';
  if (typeof value === 'boolean') return value ? '是' : '否';
  if (typeof value === 'object') return Object.entries(value).map(([k,v])=>k+' '+text(v)).join(' · ');
  return String(value);
};
function pairs(fields) {
  return '<dl class="lc-pairs">'+fields.filter(([,v])=>v!=null && v!=='' && (typeof v!=='object'||Object.keys(v).length))
    .map(([k,v])=>`<div><dt>${h(k)}</dt><dd>${h(text(v))}</dd></div>`).join('')+'</dl>';
}
function date(ms) {
  return Number.isFinite(ms) ? new Date(ms).toLocaleString('zh-CN',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}) : '';
}
export function duration(ms) {
  if (!Number.isFinite(ms)) return '未记录';
  return ms<1000 ? Math.round(ms)+' 毫秒' : (ms/1000).toFixed(2)+' 秒';
}
function score(m) {
  return m?.total>0 ? `${+(100*m.hit/m.total).toFixed(1)}%（${m.hit}/${m.total}）` : '暂无可比数据';
}
export function button(action, name, glyph='', style='link', extra='') {
  return `<button type="button" data-lc="${action}" class="${style}" ${extra}>${glyph?icon(glyph):''}${h(name)}</button>`;
}
export function pager(id,page,total) {
  const last=Math.ceil(total/pageSize);
  if(last<2)return '';
  return `<div class="lc-pager">
    <span>${page+1} / ${last} 页 · ${total} 条</span>
    ${button('page','上一页','','lc-line',`data-for="${id}" data-page="${page-1}" ${page===0?'disabled':''}`)}
    ${button('page','下一页','','lc-line',`data-for="${id}" data-page="${page+1}" ${page+1>=last?'disabled':''}`)}
  </div>`;
}
export const isEval=batch=>batch?.purpose==='eval';
export const modeText=mode=>mode==='embedded'?'本地 AI 转换':'快速转换';

export function steps(step,evaluation=false) {
  const labels=['导入测试题','独立测试','导入答案','判题纠错',evaluation?'评估结果':'学习结果'];
  return `<ol class="lc-steps" aria-label="当前流程">${labels.map((name,i)=>
    `<li ${i===step?'aria-current="step"':i<step?'class="lc-past"':''}>
       <span aria-hidden="true">${i<step?'✓':i+1}</span><b class="lc-step-name">${name}</b>
     </li>`).join('')}</ol>`;
}

function fileButtons(answer) {
  const word=answer?'答案':'题目';
  return `<div class="lc-tools">
    <input id="lc-file" type="file" hidden aria-label="导入${word}" accept=".txt,.json,.csv,.tsv,.xlsx">
    ${button('file','导入'+word,'import','lc-line')}
    ${button('templates','题目与答案模板','table','lc-template-toggle','aria-expanded="false" aria-controls="lc-templates"')}
    ${answer?button('copyBatch','复制本批答案模板'):''}
  </div>`;
}
function templates(answer){
  const row=(kind,title)=>`<div class="lc-heading lc-bank-row">
      <strong>${title}</strong>
      <div class="lc-tools">
        ${['xlsx','csv'].map(f=>button('blank',f==='xlsx'?'Excel':'CSV','import','lc-line',
          `data-kind="${kind}" data-format="${f}" aria-label="下载${title} ${f.toUpperCase()} 空白模板"`)).join('')}
        ${button('header','复制表头','','link',`data-kind="${kind}" aria-label="复制${title}表头"`)}
      </div>
    </div>`;
  return `<section id="lc-templates" hidden aria-label="题库空白模板">
    <div class="lc-muted">题库 V1.0 · 空白模板</div>
    ${row('questions','01 题目 · 2 列')}
    ${row('answers','02 答案 · 12 列')}
    <details class="lc-formats">
      <summary>兼容旧格式</summary>
      <div class="lc-tools">
        <input id="lc-legacy" type="file" hidden accept=".csv,.xlsx">
        ${button('legacy','导入旧表格')}
        ${['json','csv','txt'].map(f=>button('download',(answer?'答案':'题目')+' '+f.toUpperCase(),'','link',`data-format="${f}"`)).join('')}
        ${button('copy','复制 JSON 模板')}
      </div>
    </details>
  </section>`;
}
function preview(draft,page,answer) {
  const {cases,warnings,unitCount}=draft.preview;
  const bank=draft.format==='bank';
  const start=page*pageSize;
  return `<div id="lc-preview" tabindex="-1">
    <div class="lc-lineup">
      <label class="lc-batch-label">批次编号<input id="lc-batch-id" ${bank&&answer?'readonly':''} maxlength="96" value="${h(draft.preview.batchId)}" autocomplete="off"></label>
      <strong>${unitCount?'已匹配 ':''}${cases.length} 题${unitCount?' · '+unitCount+' 个单元':''}</strong>
      ${bank?`<div class="lc-tools"><span class="lc-muted">导出${answer?'答案':'题目'}</span>
        ${['xlsx','csv'].map(f=>button('bankExport',f==='xlsx'?'Excel':'CSV','','link',`data-format="${f}"`)).join('')}</div>`:''}
      ${button('edit',bank?'编辑表格':'编辑原文','edit')}
    </div>
    ${warnings?.length ? `<div class="lc-caution"><strong>导入时发现</strong>
      ${warnings.slice(0,5).map(w=>h(w)).join('<br>')}
      ${warnings.length>5?`<details><summary>展开其余 ${warnings.length-5} 项</summary>${warnings.slice(5).map(w=>h(w)).join('<br>')}</details>`:''}</div>` : ''}
    ${cases.slice(start,start+pageSize).map((item,n)=>`<div class="lc-pair">
      <label>题号<input data-case="${start+n}" ${bank?'readonly':''} maxlength="96" value="${h(item.caseId)}" aria-label="第 ${start+n+1} 题题号" autocomplete="off"></label>
      <div>${answer ? answerBody(item) :
        `<div class="lc-literal">${h(item.sourceText)}</div>${bank?'':muted([label(types,item.sourceType),item.station,item.scenarioGroup].filter(Boolean).join(' · '))}`}</div>
    </div>`).join('')}
    ${pager('preview',page,cases.length)}
  </div>`;
}

export function entryForm(draft,detail,page,backLabel) {
  const answer=draft.kind==='answers', batch=detail?.batch, shown=draft.preview;
  const empty=answer ? '从 Excel 复制完整的 12 列答案，或导入 02-答案。' : '从料盘拿起垫片，放入夹具。\n观察显示屏，确认检测结果。';
  const mainAction=draft.replace?'保存并重新判题':answer ? (isEval(batch)?'判题与纠错':'判题并学习') : '开始测试';
  const prompt=answer ? '粘贴答案表，或按「题号 代码」逐行输入' : '粘贴「题号、题目」两列，或每行输入一道题';
  return `<form id="lc-entry" novalidate>
    <div class="lc-heading">
      <div class="lc-tools">
        ${button('back',backLabel||'上一步','','lc-line lc-back',backLabel?'':'hidden')}
        <h3>${answer?'参考答案':'测试题'}</h3>
      </div>
      ${fileButtons(answer)}
    </div>
    ${templates(answer)}
    <div id="lc-clipboard" hidden></div>
    <label class="lc-muted" for="lc-text" ${shown?'hidden':''}>${prompt}</label>
    <div class="lc-input" ${shown?'hidden':''}>
      <textarea id="lc-text" aria-label="${answer?'参考答案':'测试题'}" aria-describedby="lc-error" autocapitalize="off" autocomplete="off" spellcheck="false"
        rows="${answer?4:7}" placeholder="${h(empty)}"></textarea>
      <div class="lc-input-info">${muted(draft.filename||'Excel · CSV · TXT · JSON')}${button('preview','预览并检查','table')}</div>
    </div>
    ${shown?preview(draft,page,answer):''}
    ${!answer?`<details id="lc-config">
      <summary>${icon('settings')}测试设置<span id="lc-config-label">${configLabel(draft)}</span>${icon('down')}</summary>
      <div class="lc-fields">
        <label>题目来源<select id="lc-source" ${shown&&draft.format!=='bank'?'disabled':''}>${options([['synthetic','合成测试'],['production','实际生产']],draft.sourceType)}</select></label>
        <label>作答方式<select id="lc-mode">${options([['local','词库与规则']],draft.mode)}</select></label>
        <label>用途<select id="lc-purpose">${options([['learn','用于学习'],['eval','独立评估 · 不写入知识']],draft.purpose)}</select></label>
      </div>
    </details>`:''}
    <div class="lc-submit">
      ${answer?`<label class="lc-agree"><input type="checkbox" id="lc-reviewed" aria-describedby="lc-error" required ${draft.reviewed?'checked':''}>这些是我人工审核过的参考答案</label>`:''}
      <button class="primary" type="submit">${icon(answer?'audit':'convert')}<span id="lc-submit-label" data-action-name="${mainAction}">${mainAction}</span></button>
    </div>
  </form>`;
}
export function configLabel(draft) {
  const type = draft.preview && draft.format!=='bank' ? [...new Set(draft.preview.cases.map(c=>label(types,c.sourceType)))].join('、') : label(types,draft.sourceType);
  return [type,modeText(draft.mode),isEval(draft)?'独立评估':''].filter(Boolean).join(' · ');
}

export function batchLabel(batch) {
  return [isEval(batch)?'独立评估':batch.sharedId?'共享复核':batch.recheckedFrom?'备份复核':'学习批次',label(types,batch.sourceType),modeText(batch.mode),batch.count+' 题',batch.retryOf?'仅重试异常题':'',batch.imported?'备份只读':'',batch.withdrawnCaseIds?.length?'已撤回 '+batch.withdrawnCaseIds.length+' 题':'',batch.resumedFromVersion?'续算自 V'+batch.resumedFromVersion:''].filter(Boolean).join(' · ');
}
export function batchHistory(batches,page) {
  if(!batches.length)return '<p class="lc-empty">完成首次测试后，可以在这里查看批次或继续处理。</p>';
  const start=page*pageSize;
  return batches.slice(start,start+pageSize).map((b,n)=>`<div class="lc-list-row">
    <div><strong>${h(b.batchId)}</strong> ${badge(label(phases,b.phase),b.phase==='done'?'ok':'caution')}
    <div>${muted(batchLabel(b))}</div>${muted(date(b.updatedAt))}</div>
    <div class="lc-tools">
      ${button('batch',b.phase==='done'||b.imported?'查看结果':'继续处理','','lc-line',`data-index="${start+n}"`)}
      ${button('delete','删除批次','delete','lc-delete',`data-batch="${h(b.batchId)}" aria-label="删除批次 ${h(b.batchId)}"`)}
    </div>
  </div>`).join('')+pager('history',page,batches.length);
}

function stats(fields) {
  return `<dl class="lc-stats">${fields.map(([k,v])=>`<div><dt>${h(k)}</dt><dd>${h(v??'—')}</dd></div>`).join('')}</dl>`;
}
function paired(result) {
  const cost=result ? `<p class="lc-muted">对照耗时 ${h(duration(result.elapsedMs))} · 模型调用 ${h(result.callCount??'—')} 次 · 知识版本 ${h(result.version??'—')}</p>` : '';
  if(!result?.paired) return `<p class="lc-muted">尚未验证泛化效果${result?.excluded?' · 排除 '+h(result.excluded)+' 题':''}</p>${cost}`;
  return `<h4>独立评估 · 代码序列完全匹配</h4>${stats([
    ['关闭学习增强',score(result.before)],['启用学习增强',score(result.after)],
    ['可比题目',result.paired],['排除',result.excluded]
  ])}${cost}<p class="lc-muted">仅统计本批可比题目，少量样本不能说明生产准确率。</p>`;
}
const counters = counts => [
  ['审核案例',counts?.cases],['已启用知识',counts?.active],['候选知识',counts?.candidate],['已隔离',counts?.quarantine]
];
export function summary(detail) {
  const {report:r,batch:b}=detail, evalMode=isEval(b), complete=b.phase==='done';
  const pending=Number.isFinite(r.completed) ? Math.max(0,r.total-r.completed) : null;
  const errors=r.errors||[];
  const canAdd=complete && !b.imported && r.missing>0;
  const canCompare=evalMode && complete && !b.imported;
  const canReflect=!evalMode && complete && !b.imported && r.deferred>0;
  const phase=b.phase==='paused'?(b.cancelled?'已取消 · 进度已保存':'已暂停'):'进度已保存';
  const metrics=[
    ['整题代码序列完全匹配',r.sequence],['语义事件',r.semantics],['标准语句',r.standard],['动作拆合',r.boundary],['编码覆盖率',r.coverage]
  ];
  return `<div class="lc-heading">
      <h3>${b.imported?'备份记录':complete?(evalMode?'评估结果':'本批结果'):phase}</h3>
      <div class="lc-tools">
        ${complete&&!b.imported&&!b.sharedId?button('regrade','重新判题','audit','lc-line'):''}
        ${r.recheckable?button('recheck','重新核验并学习','audit','lc-line'):''}
        ${canAdd?button('supplement',`补充答案（${r.missing}）`,'plus','lc-line'):''}
        ${canCompare?button('compare','对比学习前后','audit','lc-line'):''}
        ${complete||b.imported?button('new','新建测试','plus','primary'):button('resume','继续处理','convert','primary')}
      </div>
    </div>
    ${!complete?`<p>已保存首答 ${h(r.completed)} / ${h(r.total)} 题 · 失败 ${h(r.failed)} · 待核实 ${h(r.pending)}</p>`:
      r.units?.coverage.total?unitReport(r,evalMode):stats([[(b.recheckedFrom||b.sharedId)?'本机复算匹配':'首次代码全匹配',score(r.sequence)],['参考纠错完成',score(r.corrected)],['待核实',r.pending],['缺少答案',r.missing??0]])}
    ${b.imported && b.ruleConflict?'<p class="lc-caution">备份规则与当前版本不符，仅供核对。</p>':''}
    ${b.recheckedFrom?'<p class="lc-muted">本机复核自 '+h(b.recheckedFrom)+'，不计入独立评估。</p>':''}
    ${b.error?`<div class="lc-caution">${h(b.error)}</div>`:''}
    ${evalMode && complete ? paired(r.evaluation):''}
    <details class="lc-report">
      <summary>${evalMode?'评估报告':'学习报告'}</summary>
      <p class="lc-muted">共 ${h(r.total)} 题 · 未完成首答 ${h(pending??'—')} · 失败 ${h(r.failed)} · 不可评估 ${h(r.unassessed??0)} · 隔离 ${h(r.conflicts??0)}</p>
      ${canReflect?`<div class="lc-lineup">
        <p class="lc-muted">${h(r.deferred)} 题尚待归因，已保留规则审核结果。</p>
        ${button('reflect','补做本机 AI 归因','ai','lc-line')}
      </div>`:''}
      <h4>${b.sharedId?'本机复算':b.recheckedFrom?'备份复算':'首次独立作答'}</h4>
      <table class="lc-report-table"><thead><tr><th>指标</th><th>匹配 / 可比</th><th>未标注或不可比</th></tr></thead>
        <tbody>${metrics.map(([name,m])=>`<tr><th scope="row">${name}</th><td>${h(score(m))}</td><td>${h(m===r.coverage?'按计码单元统计':Math.max(0,r.total-(m?.total||0))+' 题')}</td></tr>`).join('')}</tbody>
      </table>
      <p>应复核却输出正式代码 ${h(r.unsafeFormal)} 次</p>
      ${pairs([['参考纠错完成',score(r.corrected)],['作答耗时',duration(r.elapsedMs)],['作答调用模型',r.callCount],['判题耗时',duration(r.gradingMs)],
        ...(evalMode?[]:[['附加学习耗时',duration(r.learningMs)],['学习调用模型',r.learningCalls]]),
        ['学习增强',b.enhanced],['知识版本',b.variedVersions?'多版本，见逐题依据':b.knowledgeVersion],['规则版本',b.ruleVersion],['模型',r.callCount||r.learningCalls?(b.resumedFromVersion?'跨版本，见逐题依据':b.modelVersion):'未调用']])}
      ${errors.length?`<h4>错误原因</h4><table class="lc-report-table"><thead><tr><th>类别</th><th>首次</th><th>重复</th><th>修正</th></tr></thead>
        <tbody>${errors.map(e=>`<tr><th scope="row">${h(e.category)}</th><td>${h(e.first)}</td><td>${h(e.repeat)}</td><td>${h(e.corrected)}</td></tr>`).join('')}</tbody>
      </table>`:''}
      ${evalMode?'':`<h4>当前本机知识</h4>${stats(counters(r.knowledge))}${paired(r.evaluation)}`}
    </details>`;
}
function sequence(codes) {
  return codes?.length ? `<strong class="lc-code">${h(codes.join(' · '))}</strong>` : '';
}
function rowBody(rows,empty='无独立代码') {
  if(!rows?.length)return muted(empty);
  return rows.map(row=>{
    const main=row.finalCode||row.code;
    const other=(row.candidates||[]).filter(c=>c!==main);
    return `<div class="lc-unit">
      ${main?sequence([main]):''}
      ${other.length?`${muted(main?'备选 ':'候选 ')}<strong class="lc-code">${h(other.join(' / '))}</strong>`:''}
      ${main || other.length ? row.quantity!=null ? ' × '+h(row.quantity) : muted(' 次数待核') : ''}
      ${row.frequency!=null && row.frequency!==1?muted(' 频率 '+row.frequency):''}
      ${muted(row.outputState||row.reviewLevel||'')}
      ${row.standardDescription?`<div>${h(row.standardDescription)}</div>`:''}
    </div>`;
  }).join('');
}
function answerBody(answer) {
  if(!answer?.expectedUnits?.length)return muted(answer?'未提供标签':'缺少答案');
  return answer.expectedUnits.map(u=>`<div class="lc-unit">
    <b>${h(u.unitId)}</b> · ${u.invalidCode?h(u.invalidCode):sequence(u.codes)}${u.quantity!=null?' × '+h(u.quantity):''} ${muted(u.status||'')}
    ${u.frequency!=null?muted(' 频率 '+u.frequency):''}
    ${u.acceptableAlternatives?.length?`<div>${muted('也接受 ')}${u.acceptableAlternatives.map(v=>sequence([v].flat())).join(' / ')}</div>`:''}
    ${u.standardDescription?`<div>${h(u.standardDescription)}</div>`:''}
    ${u.sourceEvidence||u.parameters||u.reviewNote?`<details><summary>证据与审核</summary>${pairs([
      ['片段',u.segmentIds?.join(' | ')],['原文证据',u.sourceEvidence],['参数',u.parameters],
      ['参数来源',u.parameterSources],['审核备注',u.reviewNote]
    ])}</details>`:''}
    ${!u.codes?.length && !u.standardDescription && !u.status?muted(u.events?.length?'仅含语义标签':'缺少标签'):''}
  </div>`).join('');
}
function correctedBody(c) {
  if(!c)return muted('尚未判题');
  if(c.status==='保留审核参考')return `<p>${sequence(c.referenceCodes)}</p>${muted('已保留参考，尚未独立复算通过')}`;
  if(c.status==='已隔离')return muted('已隔离，不采用参考答案');
  return `${c.rows?.length ? c.rows.map(row=>rowBody([row])+
    (c.status==='部分重新推导'?muted(row.source):'')).join('') : sequence(c.derivedCodes)}${muted(c.status)}`;
}
function detailsTag(n,name) {
  return `<details class="lc-audit" data-entry="${n}"><summary>${h(name)}</summary></details>`;
}
export function predictions(detail,page) {
  const supplement=detail.batch.phase==='done', start=page*pageSize;
  const entries=detail.entries.map((e,index)=>({e,index})).filter(({e})=>!supplement||!e.answer);
  return `<section aria-labelledby="lc-first" class="lc-sheet">
    <div class="lc-heading"><h3 id="lc-first" tabindex="-1">首次预测 ${muted((supplement?'待补答案 ':'')+entries.length+' 题')}</h3>
    ${!supplement && detail.report.failed?button('retryFailed','另建批次重试异常题 · '+detail.report.failed,'refresh','lc-line'):''}</div>
    ${entries.slice(start,start+pageSize).map(({e,index})=>{
      const p=e.firstPrediction;
      return `<div class="lc-prediction"><div><strong>${h(e.caseId)}</strong>
        <span class="lc-literal">${h(e.question.sourceText)}</span></div>
        <div>${p?.error||e.error?`<p class="lc-caution">${h(p?.error||e.error)}</p>`:''}
          ${rowBody(p?.rows)}</div>
        ${detailsTag(index,'查看依据')}
      </div>`;
    }).join('')}
    ${pager('entries',page,entries.length)}
  </section>`;
}
export function resultList(detail,page,focusIssues) {
  const {entries}=detail;
  const rows=entries.map((e,index)=>({e,index})).filter(({e})=>
    !focusIssues || e.judgement?.units?.some(u=>u.waiting||u.quarantine) || e.judgement?.verdict!=='正确' || e.error || e.learning?.error || e.judgement?.validation==='quarantine'
  ).sort((a,b)=>priority(b.e)-priority(a.e));
  const start=page*pageSize;
  return `<section class="lc-sheet" aria-labelledby="lc-rows">
    <div class="lc-heading">
      <h3 id="lc-rows" tabindex="-1">逐题对照 ${muted(rows.length+' 题')}</h3>
      <label class="lc-agree"><input id="lc-issues" type="checkbox" ${focusIssues?'checked':''}>只看差异与待核实项</label>
    </div>
    ${rows.slice(start,start+pageSize).map(({e,index})=>{
      const g=e.judgement, p=e.firstPrediction;
      const quarantined=g?.validation==='quarantine';
      const message=quarantined?'答案已隔离':g?.verdict||((p?.error||e.error)?'运行异常':p?'已作答':'待处理');
      return `<article class="lc-case">
        <div class="lc-id"><strong>${h(e.caseId)}</strong>
        ${badge(message,quarantined?'danger':Object.hasOwn(gradeClass,message)?gradeClass[message]:'')}
        ${g?.category?muted(g.category):''}
        ${detail.batch.phase==='done'&&!detail.batch.imported&&!detail.batch.sharedId&&e.answer?
          button('revise','修改答案','','link','data-index="'+index+'"')+button('removeAnswer','撤销答案','','lc-delete','data-index="'+index+'"'):''}</div>
        <p class="lc-literal">${h(e.question.sourceText)}</p>
        <div class="lc-cols">
          <div><h4>首次预测</h4>${rowBody(p?.rows,p?.error||e.error||(!p?'未完成':'无独立代码'))}</div>
          <div><h4>审核答案</h4>${answerBody(e.answer)}</div>
          <div><h4>修正结果</h4>${correctedBody(g?.correctedResult)}</div>
        </div>
        ${unitDetails(e,detail.batch)}
        ${e.error?`<p class="lc-caution">${h(e.error)}</p>`:''}
        ${g?.reason && g.verdict!=='正确'?`<p class="lc-why">${h(g.reason)}</p>`:''}
        ${detailsTag(index,e.comparison?'查看依据与增强对照':e.learning?.knowledgeIds?.length?'查看依据与学习记录':'查看依据')}
      </article>`;
    }).join('')||'<p class="lc-empty">没有符合条件的结果。取消筛选可查看全部题目。</p>'}
    ${pager('entries',page,rows.length)}
  </section>`;
}

function factSummary(item) {
  return pairs([
    ['知识编号',item.id],['类别',label(kinds,item.kind)],['等级',item.level],['记录状态',item.status?label(statuses,item.status):''],
    ['来源',item.sourceType?label(types,item.sourceType):''],['提示',item.hint],['依据',item.evidence],
    ['适用于',item.scope],['排除条件',item.exclude],['原因',item.reason],['停用或隔离原因',item.disabledReason],['规则版本',item.ruleVersion]
  ]);
}

function comparison(pair) {
  if(!pair)return '';
  return `<h4>独立对照</h4><div class="lc-cols lc-compare">${['off','on'].map(key=>{
    const p=pair[key];
    return `<div><h4>${key==='on'?'启用':'关闭'}学习增强</h4>
      ${rowBody(p?.rows,p?.error||(p?'无独立代码':'尚未作答'))}
      ${p?pairs([['知识版本',p.knowledgeVersion],['作答耗时',duration(p.elapsedMs)],['模型调用',p.callCount]]):''}
    </div>`;
  }).join('')}</div>`;
}

function modelUsage(runtime) {
  return (runtime||[]).filter(s=>s?.executed||s?.ms>0).map(s=>
    [s.backend,Number.isFinite(s.ms)?duration(s.ms):''].filter(Boolean).join(' · ')
  ).join('\n');
}

export function audit(e) {
  const p=e.firstPrediction, g=e.judgement, learn=e.learning, r=learn?.reflection;
  const differences=g?.differences||[];
  const facts=learn?.items||[];
  const observed=(p?.semanticActions||[]).map(a=>[a.eventId,a.hand,a.originalVerb,a.objectName||a.object,a.executionStatus].filter(Boolean).join(' ')).filter(Boolean);
  return `<div class="lc-more">
    ${comparison(e.comparison)}
    ${g ? pairs([
      ['审核范围',label(validation,g.validation)],['首次差异',g.stage],['原因',g.reason],['审核备注',e.answer?.reviewNote],
      ['参考代码',g.correctedResult?.referenceCodes?.join(' · ')],['规则重算',g.correctedResult?.derivedCodes?.join(' · ')],
      ['修正来源',[...new Set((g.correctedResult?.rows||[]).map(a=>a.source).filter(Boolean))].join(' · ')]
    ]):''}
    ${g?.units?.length?`<details><summary>单元证据与复算</summary>${g.units.map(u=>pairs([
      ['单元',u.unitId],['原文证据',u.evidenceValid?'已定位':'未核实'],['对齐',u.alignment],['关联单元',u.dependsOn],
      ['首次问题',u.error],['复算',u.replay],['已核实字段',u.verifiedFields],['关联知识',u.knowledgeIds],
      ['待核实',u.waiting],['隔离原因',u.quarantine]
    ])).join('')}</details>`:''}
    ${differences.length?`<details><summary>判题差异 · ${differences.length} 项</summary>${differences.map(d=>`<div class="lc-diff"><strong>${h(d.stage)} · ${h(d.reason)}</strong>${pairs([
      ['首次',text(d.predicted)],['参考',text(d.expected)],['原文证据',d.evidence],['计码单元',d.unitId]
    ])}</div>`).join('')}</details>`:''}
    ${(e.answer?.expectedUnits||[]).filter(u=>u.sourceEvidence||u.events?.length||u.parameters).map(u=>pairs([
      ['参考单元',u.unitId],['原文证据',u.sourceEvidence],['动作标签',u.events?.map(a=>[a.hand,a.verb,a.object,a.completion,a.relation].filter(Boolean).join(' ')).filter(Boolean).join('、')],['审核参数',u.parameters],['参数来源',u.parameterSources],['单元审核备注',u.reviewNote]
    ])).join('')}
    ${(r || facts.length || learn?.knowledgeIds?.length || learn?.reason || learn?.error)?`<h4>本次学习</h4>
      ${pairs([['结论',learn?.reason||learn?.error],['归因',r?.proposal?.reason||r?.reason],
        ['模型建议',r?.proposal?.hint],['适用条件',r?.proposal?.scope],['排除条件',r?.proposal?.exclude],
        ['反例',r?.proposal?.counterexample],['仍需核实',r?.proposal?.uncertainty],
        ['原文依据',r?.proposal?.evidence],
        ['模型调用',learn?.callCount??r?.callCount],['模型推理',modelUsage([r?.stats])],['附加耗时',duration(learn?.elapsedMs)]])}
      ${facts.length?`<details><summary>学习记录 · ${facts.length} 条</summary>${facts.map(factSummary).join('')}</details>`:learn?.knowledgeIds?.length?pairs([['知识编号',learn.knowledgeIds]]):''}`:''}
    ${g?.correctedResult?.derivedCodes?.length?`<details><summary>规则重算依据</summary>
      ${g.correctedResult.rows.map(row=>pairs([
        ['修正单元',row.unitId],['来源',row.source],['规则',row.ruleIds],['选码依据',row.reviewReason],
        ['影响因素',row.parameters],['参数来源',row.parameterSources]
      ])).join('')}</details>`:''}
    ${p?`<details ${g?'':'open'}><summary>首次预测依据</summary>${pairs([
      ['来源',label(types,e.question.sourceType)],['工站',e.question.station],['场景组',e.question.scenarioGroup],
      ['识别动作',observed.join('\n')],['使用模型',p.callCount?p.modelVersion:''],['模型调用',p.callCount],['独立作答',duration(p.elapsedMs)],
      ['模型推理',modelUsage(p.runtime)],['学习增强',p.enhanced],
      ['作答状态',p.error||p.status],['规则版本',p.ruleVersion],['知识版本',p.knowledgeVersion]
    ])}
    ${(p.rows||[]).map(row=>pairs([
      ['单元',row.codingUnit?.unitId],['拆合依据',[row.codingUnit?.decision,row.codingUnit?.basis].filter(Boolean).join(' · ')],
      ['关联事件',row.semanticActionIds?.join('、')],['规则',row.ruleIds?.join('、')],
      ['数量',row.quantity],['频率',row.frequency],
      ['选码依据',row.reviewReason],['影响因素',row.parameters],['参数来源',row.parameterSources]
    ])).join('')}
    ${(p.trace||[]).map(t=>pairs([['命中知识',t.id],['使用阶段',t.stage],['参与判断',t.used],['原因',t.reason]])).join('')}</details>`:''}
  </div>`;
}

export function knowledgePage(data,filter,overview,versionPage=0) {
  const {items,total,versions,version}=data, {query,status,kind,page}=filter;
  const start=versionPage*pageSize;
  return `<section class="lc-sheet">
    <div class="lc-heading"><h3>本机知识 ${muted('版本 '+version)}</h3>${button('history','批次记录与删除','table','lc-line')}</div>
    ${stats(counters(overview.counts))}
    <form id="lc-search" class="lc-lineup">
      <label class="lc-grow">搜索案例与知识<input id="lc-query" type="search" value="${h(query)}" autocomplete="off"></label>
      <label>类别<select id="lc-kind">${options([['','全部'],...Object.entries(kinds)],kind)}</select></label>
      <label>状态<select id="lc-status">${options([['','全部'],...Object.entries(statuses)],status)}</select></label>
      <button type="submit" class="primary">搜索</button>
      ${query||status||kind?button('reset','清除筛选'):''}
    </form>
    <div id="lc-matches" tabindex="-1" class="lc-muted">共 ${h(total)} 条</div>
    ${items.map((it,i)=>`<div class="lc-list-row">
      <details class="lc-item"><summary>
        ${badge(label(statuses,it.status),it.status==='active'?'ok':it.status==='candidate'?'caution':it.status==='quarantine'?'danger':'')}
        <strong>${h(label(kinds,it.kind))}</strong> ${muted(it.level)}
        <span>${h(it.trigger||it.evidence||it.hint||it.id)}</span>
      </summary>
      ${factSummary(it)}
      ${pairs([['学习内容',it.focus],['潜在影响',it.impact],['更新',date(it.updatedAt)],['使用记录',it.usage?.length?'最近 '+it.usage.length+' 次检索':'尚无本机转换记录']])}
      ${(it.usage||[]).map(x=>'<p>'+h([date(x.time),'转换 '+x.run,'v'+x.version,x.segmentIds.join('、'),x.stage,x.semanticChange,x.boundaryEffect,x.codeEffect,x.modelEffect,x.conflicts?.length?'冲突 '+x.conflicts.join('、'):''].filter(Boolean).join(' · '))+'</p>').join('')}
      ${pairs([['独立支持',it.supportCount],['版本',it.version],['反例',(it.counterexamples||[]).map(c=>[c.evidence,c.reason].filter(Boolean).join(' · '))]])}
      ${it.sources?.length?pairs([['来源题目',it.sources.map(s=>s.batchId+' / '+s.caseId+(s.unitId?' / '+s.unitId:'')).join('、')]]):''}
      </details>
      ${it.status==='active'?button('disable','停用','','lc-line',`data-index="${i}" aria-label="停用 ${h(it.id)}"`):''}
    </div>`).join('')||`<p class="lc-empty">${query||kind||status?'没有找到匹配项，请更改关键词或清除筛选。':'完成学习后，这里会显示通过审核的案例和提取的知识。'}</p>`}
    ${pager('knowledge',page,total)}
    <details class="lc-report" id="lc-versions" tabindex="-1"><summary>知识版本与回滚</summary>
      ${versions.length?versions.slice(start,start+pageSize).map(v=>`<div class="lc-list-row"><div><strong>版本 ${h(v.version)}</strong> ${muted(date(v.time))}
      <div>${h(v.reason)}</div></div>${v.version===version?muted('当前版本'):button('rollback','回滚到此版本','','lc-line',`data-version="${h(v.version)}"`)}</div>`).join(''):muted('暂无版本变更')}
      ${pager('versions',versionPage,versions.length)}
    </details>
    <details class="lc-report"><summary>独立评估</summary>${paired(overview.evaluation)}</details>
  </section>`;
}

export function backups() {
  return `<section id="lc-sync" class="lc-sheet" aria-label="个人同步"></section>
  <section class="lc-sheet">
    <h3>导出数据</h3>
    <p class="lc-muted">数据保存在当前浏览器。换设备前，请下载完整备份。</p>
    <div class="lc-lineup">
      <label class="lc-grow">导出内容<select id="lc-export-kind">
        ${options([['all','完整学习备份'],['tests','测试题、首次预测与答案'],['training','学习案例与知识'],['evaluation','独立评估集与结果'],['jsonl','已审核案例 · JSONL']])}
      </select></label>${button('backup','导出','export','primary')}
    </div>
    <div class="lc-restore">
      <h3>恢复备份</h3>
      <p class="lc-muted">导入记录只读。打开学习批次，复核答案后可重新学习。</p>
      <input type="file" id="lc-restore-file" accept=".json,application/json" aria-label="选择备份文件" hidden>
      ${button('restore','选择备份文件','import','lc-line')}
      <p role="status" id="lc-restored"></p>
    </div>
  </section>`;
}

function priority(e){
  if(e.learning?.error||e.judgement?.units?.some(u=>u.quarantine||u.waiting))return 2;
  return e.judgement?.verdict==='正确'?0:1;
}
function unitReport(r,evaluation){
  const u=r.units;
  const rates=[['首次准确率',score(u.first)],['可评估覆盖率',score(u.coverage)],
    ['首次错误',u.errors+' 个单元'],['成功纠正',score(u.corrected)]];
  const facts=[['整题全匹配',score(u.whole)],['待核实',u.pending],['局部隔离',u.isolated],['缺答案',r.missing+' 题']];
  if(!evaluation)facts.push(['新增生效',u.activated],['新增候选',u.candidates],['本批写入 / 当前生效',u.committed+' / '+u.active],['学习耗时',duration(r.learningMs)]);
  const note=evaluation?'独立评估不写入知识':!u.activated&&!u.candidates?'未新增知识 · '+(u.causes[0]||'请核对判题记录'):'';
  const fallback=u.fallback?'含 '+u.fallback+' 个本地回退单元，不能单独代表模型准确率。':'';
  const reason=u.coverage.total>u.coverage.hit?'不可评估 '+(u.coverage.total-u.coverage.hit)+' 个单元，见下方单元原因。':'';
  return stats(rates)+stats(facts)+'<div class="lc-muted">'+h([fallback,note,reason].filter(Boolean).join('　'))+'</div>';
}
function unitDetails(e,batch){
  const j=e.judgement;
  if(!j?.units?.length)return '';
  const labels=j.units.map(u=>{
    const pieces=[u.unitId,u.quarantine?'局部隔离':u.firstCorrect===null?'待人工确认':u.firstCorrect?'首次正确':'预测错误',
      u.correction==='已自动纠正'?u.correction:u.validity==='accepted'&&u.replay!=='通过'?'已保留参考，尚未独立复算通过':'',
      !batch.imported&&u.written?'已写入':'',!batch.imported&&u.effective?'已生效':'',!batch.imported&&u.candidate?'候选经验':''];
    return '<div class="lc-unit">'+badge(pieces.filter(Boolean).join(' · '),u.quarantine?'danger':u.waiting?'caution':'ok')+
      ' '+h([u.error,u.waiting,u.quarantine].filter(Boolean).join(' · '))+'</div>';
  }).join('');
  const info=(e.learning?.items||[]).map(k=>{
    const uid=j.units.find(u=>u.knowledgeIds?.includes(k.id))?.unitId;
    const link=j.aligned?.find(l=>l.unitId===uid);
    const state=j.units.find(u=>u.unitId===uid);
    const cause=state?.error||state?.waiting||(state?.firstCorrect?'首次匹配':'待核实');
    return '<div class="lc-unit">'+badge(k.level+' · '+label(statuses,batch.imported?'quarantine':k.liveStatus||k.status))+
      ' '+h(k.hint)+pairs([['首次',cause],['核实结果',link?.revision||k.evidence],['适用',k.scope],
      ['排除',k.exclude],['独立支持',k.supportCount],['知识编号',k.id]])+'</div>';
  }).join('');
  return labels+(e.learning?.error?'<p class="lc-caution">'+h(e.learning.error)+'</p>':'')+
    (info?'<details class="lc-report"><summary>本次学到了什么 · '+e.learning.items.length+' 条</summary>'+info+'</details>':'');
}

// Shared presentation for automatic and manual tasks.
export {badge,pairs,date,stats,score,rowBody,answerBody,correctedBody,unitDetails};
