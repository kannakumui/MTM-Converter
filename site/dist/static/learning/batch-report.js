import {escape as h,options} from '../common.js';
import {button,badge,pairs,date,stats,score,rowBody,answerBody,correctedBody,unitDetails,
  duration,modeText,pageSize,audit} from './views.js';
import {studyResults,comparisonLabels,adoption,decisionChanged} from './report.js';

export const purposes={learn:'整批学习',split:'学习并评估',eval:'仅独立评估'};
const roles={learn:'学习',validation:'验证',test:'最终盲测'};
const phases={answering:'作答中',awaitingAnswers:'待答案',grading:'判题中',learning:'纠错与学习',
  evaluating:'评估中',paused:'已暂停',cancelled:'已取消',partial:'部分完成',done:'已完成',
  failed:'处理失败',rolledBack:'已回滚',scoring:'评分中',publishing:'写库中',awaitingScores:'待评估答案'};
const changes={improved:'错变对',regressed:'对变错',sameRight:'仍正确',sameWrong:'仍错误',excluded:'不可比'};
const heading=t=>phases[t.phase]||t.stage||'进度已保存';
const n=v=>Number.isFinite(v)?v:'—';
const signed=v=>Number.isFinite(v)?(v>0?'+':'')+v:'不可计算';
const pp=v=>Number.isFinite(v)?signed(v)+' 个百分点':'不可计算';
const ratio=m=>m?.total?score(m):'不可计算';
const arms=kind=>kind==='delta'?['学习前 K0','学习后 K1']:['关闭增强','启用增强'];
const note=text=>text?'<p class="lc-caution">'+h(text)+'</p>':'';
function pages(action,page,count){
  const end=Math.ceil(count/pageSize);
  if(end<2)return '';
  return '<div class="lc-pager"><span>'+h(page+1)+' / '+h(end)+' 页</span>'+
    button(action,'上一页','','lc-line','data-page="'+(page-1)+'" '+(page?'':'disabled'))+
    button(action,'下一页','','lc-line','data-page="'+(page+1)+'" '+(page+1<end?'':'disabled'))+'</div>';
}
export function taskList(tasks,page){
  const start=page*pageSize;
  return '<section class="lc-sheet"><div class="lc-heading"><h3>本机自动任务</h3>'+
    button('autoBack','返回自动学习','','lc-line')+'</div>'+
    (tasks.slice(start,start+pageSize).map((t,i)=>`<div class="lc-list-row">
      <div><strong>${h(purposes[t.purpose])} · ${n(t.total)} 题</strong> ${badge(heading(t),t.phase==='done'?'ok':'caution')}
        <div class="lc-muted">${h([date(t.updatedAt),modeText(t.mode),t.taskId].join(' · '))}</div></div>
      <div class="lc-tools">${button('autoOpen',t.canResume?'恢复进度':'打开任务','','lc-line','data-index="'+(start+i)+'"')}
      ${button('autoDelete','删除任务','delete','lc-delete','data-index="'+(start+i)+'"')}</div>
    </div>`).join('')||'<p class="lc-empty">自动任务保存在当前浏览器。开始作答后，可在这里恢复进度。</p>')+
    pages('autoListPage',page,tasks.length)+'</section>';
}

function outcome(t){
  if(t.purpose==='learn')return '尚未验证新题泛化能力';
  const side=t.assessment?.test;
  const label=t.assessment?.kind==='delta'?'本批新增知识':'同版本增强开关';
  if(!side?.paired)return '尚未验证新题泛化能力，缺少可比的最终盲测成绩。';
  return [label+' · 盲测净改善 '+signed(side.net)+' 题（'+pp(side.deltaPP)+'）',
    '对变错 '+n(side.regressed)+' 题',side.groups<5?'独立组少，证据不足':''].filter(Boolean).join(' · ');
}
function section(data,kind,name,changed){
  if(!data?.total)return '';
  const [a,b]=arms(kind);
  const side=(key,title)=>{
    const d=data[key];
    return title+' · '+[duration(d.elapsedMs),'模型调用 '+n(d.calls)+' 次','失败 '+n(d.failures),
      '降级 '+n(d.degraded),'缺失 '+n(d.unavailable),'命中知识 '+n(d.retrieved),'实际采用 '+n(d.adopted)].join(' · ');
  };
  const body=Object.entries(comparisonLabels).map(([key,label])=>{
    const item=data.metrics?.[key];
    return `<tr><th scope="row">${h(label)}</th><td>${h(ratio(item?.before))}</td><td>${h(ratio(item?.after))}</td><td>${h(signed(item?.deltaPP))}</td></tr>`;
  }).join('');
  return `<details class="lc-report">
    <summary>${h(name)} · 可比 ${n(data.paired)} / ${n(data.total)} 题 · ${h(pp(data.deltaPP))}</summary>
    ${stats([['错变对',data.improved],['对变错',data.regressed],['净改善',signed(data.net)+' 题'],['不可比',data.excluded]])}
    <p class="lc-muted">独立可比组 ${n(data.groups)} · 可比单元 ${n(data.comparableUnits)} · 丢失覆盖 ${n(data.lost)} · 恢复覆盖 ${n(data.regained)}</p>
    ${note(data.warnings?.join(' '))}
    <div class="lc-auto-table" tabindex="0" role="region" aria-label="${h(name)}指标"><table class="lc-report-table"><thead>
      <tr><th>指标</th><th>${h(a)}</th><th>${h(b)}</th><th>差值（百分点）</th></tr></thead><tbody>${body}</tbody></table></div>
    <p class="lc-muted">↓ 表示越低越好。单元按已标注字段对照，首选命中可含候选。整题仅核对正式码。未标注字段不评分。</p>
    <p>${h(side('before',a))}</p><p>${h(side('after',b))}</p>
    <p class="lc-muted">可比题中，后侧实际采用知识 ${changed.total} 题，双方代码、数量、频率或输出状态有变化 ${changed.hit} 题。最终改善只计错变对。</p>
    ${note(data.severe?'达到严重退化阈值，需人工复核。':'')}
  </details>`;
}
function independent(pair,entries){
  if(!pair)return '';
  const changed=adoption(entries,pair);
  const name=pair.kind==='delta'?'本批新增知识的影响':'同一版本关闭与启用增强的差异';
  return `<h4>${h(name)}</h4>
    ${pair.kind==='toggle'?'<p class="lc-muted">此对照衡量当前整体增强效果，无法归因于本次学习。</p>':''}
    ${section(pair.validation,pair.kind,'验证集 · 诊断',changed.validation)}${section(pair.test,pair.kind,'最终盲测集',changed.test)}
    ${pair.policy?'<p class="lc-muted">严重退化标准为'+h(pair.policy)+'。</p>':''}`;
}
function study(t,s){
  if(!t.learnCount)return '';
  return `<details class="lc-report"><summary>学习集 · 首答、复算与知识</summary>
    ${stats([['首次整题正式全匹配',ratio(s.whole)],['首次单元准确率',ratio(s.first)],
      ['可评估单元覆盖率',ratio(s.coverage)],['错误单元复算纠正率',ratio(s.corrected)]])}
    ${stats([['已审核',s.reviewed+' 题'],['待核实',s.waiting+' 个单元'],['局部隔离',s.isolated+' 个单元'],['待归因',t.outcomes?.deferred]])}
    ${stats([['首次命中知识',ratio(s.retrieved)],['首次采用知识',ratio(s.adopted)],['首答模型调用',s.calls],['首答耗时',duration(s.elapsedMs)]])}
    <p class="lc-muted">命中与采用按学习题统计。首次成绩只使用冻结结果，复算成功不计入首次正确。</p>
    ${pairs([['审核案例 / 语义经验 / 规则建议',[s.cases,s.semantics,s.suggestions].join(' / ')],
      ['写入',t.knowledge?.written],['已生效',t.knowledge?.active],['候选',t.knowledge?.candidate],
      ['已隔离',t.knowledge?.quarantine],['已撤回',t.knowledge?.withdrawn]])}
  </details>`;
}
export function taskSummary(t,vault,editing){
  const k=t.knowledge||{},s=studyResults(t.entries),evaluate=t.purpose==='eval';
  const canEnter=t.canSubmit||t.canScore;
  const message=evaluate?'只读独立评估，不写入知识。':
    '本批形成 '+s.cases+' 条审核案例、'+s.semantics+' 条语义经验和 '+s.suggestions+' 条规则建议。';
  const complete=['partial','done','rolledBack'].includes(t.phase)&&!t.canExclude;
  const warnings=(t.warnings||[]).filter(v=>v!==t.holdReason&&!v.startsWith('尚未验证新题泛化能力'));
  return `<section class="lc-sheet">
    <div class="lc-heading"><h3>${h(purposes[t.purpose])} · ${h(vault.pending&&t.phase==='awaitingAnswers'?'待审核':heading(t))}</h3>
      <div class="lc-tools">
        ${t.canResume?button('autoResume','继续任务','convert','primary'):''}
        ${t.canRetry?button('autoRetry','仅重试失败项','refresh','lc-line'):''}
        ${t.canExclude?button('autoExclude','锁定并排除失败题','','lc-line'):''}
        ${canEnter&&!editing?button('autoSupplement','补交答案','plus','lc-line'):''}
        ${button('autoNew','新建任务','plus')}
      </div>
    </div>
    <p class="lc-muted">学习 ${n(t.learnCount)} 题 · 验证 ${n(t.validationCount)} 题 · 最终盲测 ${n(t.testCount)} 题 · ${h(modeText(t.mode))} · 已用 ${h(duration(t.elapsedMs))}</p>
    ${note(t.error)}${note(t.holdReason||(t.held?'知识已暂停启用，请检查对照中的退化和冲突。':''))}
    ${note(warnings.join(' '))}
    ${complete||t.assessment?`<p>${h(message)} ${!evaluate?'当前生效 '+n(k.active)+' 条。':''}</p><p><strong>${h(outcome(t))}</strong></p>`:''}
    ${complete||!editing?stats([['已完成',n(t.completed)+' / '+n(t.total)],['失败',t.failed],['待处理',t.pending],['本机待审',n(vault.unreviewed||0)+' 题']]):''}
    ${vault.pending?`<div class="lc-lineup lc-auto-notice"><span class="lc-grow">本机待处理 ${n(vault.pending)} 个单元，含格式或配对异常 ${n(vault.invalid)} 个。</span>
      ${canEnter?button('autoPending','核对待审内容','','lc-line'):''}</div>`:''}
    ${vault.learn||vault.holdout?`<p class="lc-muted">已审核待提交 ${n(vault.learn)} 题 · 本机封存的评估答案 ${n(vault.holdout)} 题</p>`:''}
    <div class="lc-tools">
      ${(t.canSubmit&&vault.learn)||(t.canScore&&vault.holdout)?button('autoContinue','继续提交已审核范围','convert','lc-line'):''}
      ${t.canSubmit&&t.testCount&&t.phase==='awaitingAnswers'&&!vault.learn?button('autoSkipLearning','跳过缺答，冻结当前范围并评估'):''}
      ${t.canScore&&t.phase==='awaitingScores'&&!vault.holdout?button('autoSkipEvaluation','先完成已审核范围'):''}
      ${complete||t.assessment?button('autoExport','导出汇总报告','export','lc-line'):''}
      ${!evaluate&&k.written?button('autoKnowledge','查看知识依据','book'):''}
      ${t.canRollback?button('autoRollback','回滚本次学习','backup','lc-delete'):''}
    </div>
    ${study(t,s)}${independent(t.assessment,t.entries)}${independent(t.toggleAssessment,t.entries)}
    <details class="lc-report"><summary>任务与冻结设置</summary>
      ${pairs([['任务编号',t.taskId],['最近保存',date(t.updatedAt)],['分组版本',t.groupVersion],['种子',t.seed],
        ['输入指纹',t.fingerprint],['规则版本',t.ruleVersion],['模型版本',t.modelVersion],
        ['学习前快照',t.k0],['学习后快照',t.k1],['已发布版本',t.publishedVersion]])}
      <p class="lc-muted">分组见逐题记录。导出汇总时仅保留匿名统计，排除题号、题目、答案和逐题依据。</p>
    </details>
  </section>`;
}
function itemMap(pair){
  return new Map([...(pair?.validation?.items||[]),...(pair?.test?.items||[])].map(item=>[item.caseId,item]));
}
const isIssue=(e,item)=>e.failed||e.pending||e.error||e.learning?.error||e.excluded||
  e.judgement?.units?.some(u=>u.quarantine||u.waiting)||
  item?.coverage==='lost'||['excluded','regressed','sameWrong'].includes(item?.change);
export function entries(t,vault,filter,page,issues){
  const main=itemMap(t.assessment),extra=itemMap(t.toggleAssessment);
  const pending=new Set(vault.pendingIds||[]);
  const rows=t.entries.map((e,index)=>({e,index,item:main.get(e.caseId),toggle:extra.get(e.caseId)}))
    .filter(({e,item,toggle})=>(!issues||isIssue(e,item)||isIssue(e,toggle)||pending.has(e.caseId))&&
      (!filter||e.role===filter||item?.change===filter||(filter==='lost'&&item?.coverage==='lost')||
       (filter==='facts'&&e.learning?.items?.length)));
  const start=page*pageSize;
  return `<section class="lc-sheet" id="lc-auto-rows" tabindex="-1">
    <div class="lc-heading"><h3>逐题记录 · ${rows.length} 题</h3><div class="lc-tools">
      <label class="lc-agree"><input type="checkbox" id="lc-auto-issues" ${issues?'checked':''}>仅看异常</label>
      <select id="lc-auto-filter" aria-label="筛选题目">${options([['','全部用途'],...Object.entries(roles),
        ['facts','有知识依据'],...Object.entries(changes),['lost','丢失覆盖']],filter)}</select></div></div>
    ${rows.slice(start,start+pageSize).map(({e,index,item,toggle})=>{
      const reason=e.error||e.firstPrediction?.error||item?.reason||e.judgement?.reason;
      const allow=e.role==='learn'?t.canSubmit:t.canScore;
      return `<article class="lc-case">
        <div class="lc-id"><strong>${h(e.caseId)}</strong>${badge(roles[e.role]+' · '+e.group)}
        ${badge(e.status||'进度已保存',e.failed?'danger':e.pending?'caution':'ok')}
        ${pending.has(e.caseId)?badge('本机待处理','caution'):''}
        ${item?badge(changes[item.change],item.change==='regressed'?'danger':item.change==='improved'?'ok':''):''}
        ${item?.coverage==='lost'?badge('丢失覆盖','danger'):''}
        ${toggle?badge('增强开关 · '+changes[toggle.change]):''}
        ${allow&&e.answer?button('autoAmend','修订答案','','link','data-index="'+index+'"'):''}
        ${allow&&e.role==='learn'&&e.answer?button('autoWithdraw','撤回答案','','link','data-index="'+index+'"'):''}</div>
        <p class="lc-literal">${h(e.question?.sourceText)}</p>
        ${reason?'<p class="lc-why">'+h(reason)+'</p>':''}
        <details class="lc-audit" data-auto-index="${index}"><summary>查看${e.role==='learn'?'首答与知识依据':'对照与采用依据'}</summary></details>
      </article>`;
    }).join('')||'<p class="lc-empty">没有符合筛选条件的题目。</p>'}
    ${pages('autoPage',page,rows.length)}</section>`;
}
export function entryAudit(t,index){
  const e=t.entries[index],pair=e.comparison;
  const [a,b]=arms(t.assessment?.kind||(t.purpose==='split'?'delta':'toggle'));
  const result=p=>rowBody(p?.rows,p?.error||(p?'无独立代码':'尚无冻结结果'));
  const study=e.role==='learn';
  const side=(p,j,title)=>`<div><h4>${h(title)}</h4>${result(p)}
    ${pairs([['判定',j?.verdict],['首次问题',j?.stage],['降级',p?.fallback],['错误',p?.error],
      ['命中知识',p?.trace?.map(v=>v.id)],['实际采用',p?.trace?.filter(v=>v.used).map(v=>v.id)],
      ['采用依据',p?.trace?.filter(v=>v.used).map(v=>v.reason)],['耗时',duration(p?.elapsedMs)],['模型调用',p?.callCount]])}</div>`;
  return `<div class="lc-cols">
    ${study?`<div><h4>冻结首答</h4>${result(e.firstPrediction)}</div>`:side(pair?.off,pair?.before,a)}
    <div><h4>审核参考</h4>${answerBody(e.answer)}</div>
    ${study?`<div><h4>修正结果</h4>${correctedBody(e.judgement?.correctedResult)}</div>`:side(pair?.on,pair?.after,b)}
  </div>${pair?.disabled?'<div class="lc-cols lc-compare">'+side(pair.disabled,null,'附加对照 · 关闭增强')+'</div>':''}
  ${note(pair?.excluded)}
  ${pair?pairs([['代码、数量、频率或输出状态变化',decisionChanged(pair.off,pair.on)],['首次尝试与重试次数',e.attempts]]):''}
  ${unitDetails(e,t)}
  ${audit({...e,comparison:null})}`;
}
