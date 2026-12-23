// The two workers have deliberately different interfaces. The engine receives
// just the question envelope, then at most one reviewed role per request.
import {$,state,toast,saveBlob} from '../common.js';
import {modeText} from './views.js';
import {form,preview,submitLabel,reviewNote} from './batch-form.js';
import {taskList,taskSummary,entries,entryAudit} from './batch-report.js';
import {anonymousReport} from './report.js';

const pending=new Map();
let parser,serial=0;
const unavailable='无法启动独立配对程序，已停用双文件运行。请使用两次粘贴。';
let fallback=false;
function intake(op,data){
  if(fallback)return import('../bank/batch-worker.js?v=112').then(m=>m.handle(op,data));
  if(!parser){
    try{
      parser=new Worker(new URL('/static/bank/intake.worker.mjs?v=112',document.baseURI),
        {type:'module',name:'MTM · 本机表格配对'});
    }catch{
      fallback=true;
      return intake(op,data);
    }
    parser.onmessage=({data:{id,result,error}})=>{
      const current=pending.get(id);
      pending.delete(id);
      if(error)current?.reject(Error(error));
      else current?.resolve(result);
    };
    parser.onerror=event=>{
      event.preventDefault();
      parser.terminate();
      parser=null;
      fallback=true;
      for(const call of pending.values())call.reject(Error(unavailable));
      pending.clear();
    };
  }
  return new Promise((resolve,reject)=>{
    const id=++serial;
    pending.set(id,{resolve,reject});
    try{parser.postMessage({id,op,data})}catch(e){pending.delete(id);reject(e)}
  });
}
const lines=value=>value.split(/\r\n?|\n/).filter(Boolean);
const fresh=t=>({purpose:t?.purpose||'learn',scoreOnly:!!(t&&!t.canSubmit&&t.canScore),mode:state.mode==='embedded'?'embedded':'local',
  kind:'manual',sourceType:'production',text:'',reviewed:false,scope:'all',reviewIds:'',
  validationPercent:15,testPercent:15,seed:'mtm-112',testIds:'',validationIds:''});
const gate=t=>t?.canSubmit||t?.canScore;
const idOf=t=>({taskId:t.taskId,rev:t.rev});
const scope=d=>({reviewed:d.reviewed===true,partial:d.scope==='some',reviewIds:d.scope==='some'?lines(d.reviewIds):[]});
function body(d,questions){
  const data={questions,purpose:d.purpose,mode:d.mode};
  if(d.purpose==='split'){
    data.toggle=!!d.toggle;
    if(d.kind==='manual'){
      const validationIds=lines(d.validationIds),testIds=lines(d.testIds);
      const ids=new Set(questions.map(q=>q.caseId));
      check(testIds.length,'请填写最终盲测题号，或明确选择自动分组划分。');
      check([...validationIds,...testIds].every(id=>ids.has(id)),'分组清单含未知题号，每行填写一个完整题号并保留前导零。');
      data.split={kind:d.kind,validationIds,testIds};
    }else{
      data.split={kind:d.kind,seed:d.seed,validationPercent:Number(d.validationPercent),testPercent:Number(d.testPercent)};
    }
  }
  return data;
}
function input(d,answer){
  return {file:d.edited?undefined:answer?d.answerFile:d.questionFile,text:d.text};
}
function check(ok,why){
  if(!ok)throw Error(why);
}

export function automatic({request,monitor,redraw,focus,confirmAction,refresh}){
  let task,tasks=[],vault={},draft=fresh(),attachment,initialized=false,list=false,listPage=0;
  let page=0,issues=false,filter='',previewId=0,timer;
  const stopPreview=()=>{clearTimeout(timer);previewId++};
  const reset=()=>{page=0;issues=false;filter='';list=false;stopPreview()};
  const close=()=>{task=null;attachment=null;vault={};draft=fresh();reset()};
  const discard=()=>!draft?.text&&!draft?.answerFile&&!attachment||confirmAction('放弃未提交的输入？',
    '已冻结的结果和已保存的本机待审内容保留。未提交的文件需重新选择。','放弃输入',true);
  const mayEdit=()=>gate(task)&&!vault.pending&&!vault.learn&&!vault.holdout&&
    ['awaitingAnswers','awaitingScores'].includes(task.phase);
  const intakeData=()=>({taskId:task.taskId,rev:vault.rev||0,canSubmit:!!task.canSubmit,canScore:!!task.canScore,
    entries:task.entries.map(e=>({caseId:e.caseId,sourceText:e.question.sourceText,role:e.role,
      excluded:e.excluded,reviewRevision:e.reviewRevision,segments:e.question.segments?.map(s=>s.id),units:e.answer?.expectedUnits}))});
  async function readVault(){
    vault=await intake('read',{taskId:task.taskId});
    if(vault.learn||vault.holdout)vault=await intake('ack',intakeData());
  }
  async function load(t){
    const current=await request('autoTask',{taskId:t.taskId});
    if(attachment?.taskId!==current.taskId)attachment=null;
    reset();
    task=current;vault={};draft=null;
    await readVault();
    if(mayEdit())draft=fresh(task);
  }
  async function initialize(){
    tasks=(await request('autoList')).tasks;
    if(!initialized){
      initialized=true;
      const active=tasks.find(t=>t.canResume||t.canExclude||['awaitingAnswers','awaitingScores'].includes(t.phase));
      if(active)await load(active);
    }else if(task&&!draft?.text&&!draft?.answerFile){
      if(tasks.some(t=>t.taskId===task.taskId))await load(task);
      else close();
    }
  }
  function markup(){
    if(list)return taskList(tasks,listPage);
    return (draft?form(draft,task):'')+
      (task?taskSummary(task,vault,!!draft)+entries(task,vault,filter,page,issues):'');
  }
  function mounted(){
    if($('lc-auto-text'))$('lc-auto-text').value=draft.text;
  }
  function renderPreview(result){
    draft.preview=result;
    if($('lc-auto-preview'))$('lc-auto-preview').innerHTML=preview(result,!!task);
  }
  function inspectSoon(){
    stopPreview();
    timer=setTimeout(()=>inspect(),260);
  }
  async function inspect(plain){
    if(!draft)return;
    stopPreview();
    const expected=previewId,d=draft;
    try{
      const args=input(d,!!task);
      if(!args.file&&!args.text.trim())return renderPreview(null);
      const result=await (task?
        intake('preview',{...intakeData(),...args,...scope(d),replace:d.replace}):
        intake('questions',{...args,plain}));
      if(expected!==previewId||draft!==d)return;
      if(result.text!==undefined){
        d.text=result.text;
        delete result.text;
        if($('lc-auto-text'))$('lc-auto-text').value=d.text;
      }
      renderPreview(result);
    }catch(e){
      if(expected!==previewId||draft!==d)return;
      const plain=!task&&!d.questionFile&&!d.text.includes('\t')&&!/^"?题号"?[,，]/.test(d.text);
      renderPreview({error:e.message,plain});
    }
  }
  function reviewChanged(){
    if(!$('lc-auto-reviewed'))return;
    $('lc-auto-reviewed').checked=draft.reviewed;
    $('lc-auto-review-note').textContent=reviewNote(draft);
    $('lc-auto-submit').querySelector('span').textContent=submitLabel(draft,!!task);
  }
  function edit(el){
    if(!draft)return;
    const key=el.id.slice(8);
    if(el.type==='checkbox')return;
    if(key==='text'){
      draft.text=el.value;
      draft.edited=true;
      draft.reviewed=false;
      if(!draft.files){
        draft.answerFile=draft.questionFile=null;
        $('lc-auto-filename').textContent='Excel · CSV · 制表符文本';
      }else $('lc-auto-filename').textContent='已在本机编辑题目';
      renderPreview(null);
      inspectSoon();
    }else if(['reviewIds','validationIds','testIds','seed','validationPercent','testPercent'].includes(key)){
      draft[key]=el.value;
      draft.reviewed=false;
      if(task&&key==='reviewIds')inspectSoon();
    }
    reviewChanged();
  }
  async function addFile(which,file){
    if(!file||!draft||$('lc-screen').hidden)return;
    check(/\.(xlsx|csv|tsv|txt)$/i.test(file.name),'请选择 Excel、CSV 或制表符文本文件。');
    draft.reviewed=false;
    if(which==='a'&&draft.files){
      // Keep the live File reference in this tab. No read, blob clone, name,
      // answer bytes or audit approval ever accompanies autoStart.
      draft.answerFile=file;
      redraw(null);
      return;
    }
    stopPreview();
    if(which==='a'){draft.answerFile=file;draft.editPending=false;draft.replace=false}
    else draft.questionFile=file;
    draft.edited=false;draft.text='';draft.preview=null;
    redraw(null);
    await inspect();
  }
  function change(el){
    const key=el.id.slice(8);
    if(key==='filter'||key==='issues'){
      if(key==='filter')filter=el.value;
      else issues=el.checked;
      page=0;redraw(el.id);return;
    }
    if(!draft)return;
    if(key==='reviewed'){draft.reviewed=el.checked;reviewChanged();if(task)inspectSoon();return}
    if(key==='toggle'){draft.toggle=el.checked;return}
    if(!['purpose','scope','kind','mode','sourceType'].includes(key))return;
    draft[key]=el.value;
    draft.reviewed=false;
    if(task&&key==='scope')inspectSoon();
    if(key==='mode')$('lc-auto-config').textContent=modeText(draft.mode);
    if(['purpose','scope','kind'].includes(key))redraw(el.id);
    reviewChanged();
  }

  async function seal(d){
    check(gate(task),'请先完成预测，已保存的进度可继续。');
    const data={...intakeData(),...input(d,true),...scope(d),replace:d.replace,editPending:d.editPending};
    const sealed=await intake('seal',data);
    vault=sealed.index;
    draft=null;
    attachment=null;
    return sealed.result;
  }
  async function execute(op,bodyArg={},plan){
    stopPreview();
    reset();
    await monitor(async job=>{
      const call=async (name,extra={})=>{
        const payload=name==='autoStart'?extra:{...idOf(task),...extra};
        const result=await job.run(name,payload);
        task=result;
        draft=null;
        await readVault();
      };
      const release=async kind=>{
        const text=await intake('ready',{...intakeData(),kind});
        if(!job.stopped())await call(kind==='learn'?'autoGrade':'autoScore',{text,reviewed:true});
      };
      try{
        if(op==='autoStart'){
          await call(op,bodyArg);
          const duplicate=tasks.some(t=>t.taskId===task.taskId);
          if(!duplicate){
            tasks.unshift({taskId:task.taskId});
            if(plan)attachment={...plan,taskId:task.taskId};
          }else toast('已打开相同任务的原记录，未重新作答或替换答案。');
        }else if(op!=='autoContinue'&&op!=='seal')await call(op,bodyArg);
        if(['autoRollback','autoWithdraw'].includes(op))return;
        if(attachment&&task.canExclude&&!job.stopped())await call('autoExclude');
        if(job.stopped())return;
        const unattended=!!attachment;
        const selected=unattended?attachment:op==='seal'?plan:null;
        let submitted=false;
        if(selected&&gate(task)){
          job.stage('在本机配对并分区封存');
          if(unattended){
            attachment=null;
            draft={...fresh(task),...selected,reviewed:false};
          }
          const result=await seal(selected);
          submitted=result.reviewed>0;
          if(!submitted||job.stopped())return;
        }else if(op==='autoStart')return;
        const committing=submitted||op==='autoContinue'||op==='autoResume'||op==='autoExclude'||op==='autoRetry';
        if(committing&&task.canSubmit&&vault.learn)await release('learn');
        else if(submitted&&task.phase==='awaitingAnswers'&&vault.holdout)
          await call('autoGrade',{skipLearning:true});
        if(job.stopped())return;
        if(task.canExclude&&unattended)await call('autoExclude');
        if(job.stopped())return;
        if(task.canScore&&vault.holdout)await release('holdout');
        else if(task.phase==='awaitingScores'&&(submitted||op==='autoResume'||op==='autoGrade')&&task.learnCount)
          await call('autoScore',{skipEvaluation:true});
      }catch(error){
        const id=job.id()||task?.taskId;
        if(id){
          try{
            task=await request('autoTask',{taskId:id});
            await readVault();
          }catch{ /* keep the original error and any unsaved edits */ }
        }
        throw error;
      }finally{
        if(task&&!draft&&mayEdit())draft=fresh(task);
        await refresh();
      }
    },task);
  }

  async function submit(){
    if(!draft)return;
    stopPreview();
    const d={...draft};
    if(task){
      check(gate(task),'请先继续任务，完成对应的冻结步骤。');
      check(d.answerFile||d.text.trim(),'请先粘贴答案或导入文件。');
      return execute('seal',{},d);
    }
    check(!d.files||d.questionFile&&d.answerFile,'请选择独立的题目文件和答案文件。');
    check(!d.files||!fallback,unavailable);
    check(!d.files||!d.reviewed||d.scope!=='some'||lines(d.reviewIds).length,'请填写已审核的题号。');
    check(!d.files||d.questionFile!==d.answerFile,'请使用两份独立文件。');
    if(!d.text.trim()&&!d.questionFile)throw Error('请先粘贴整批题目或导入题目文件。');
    let result;
    try{result=await intake('questions',{...input(d,false),commit:true,sourceType:d.sourceType})}
    catch{
      await inspect();
      focus('lc-auto-preview');
      return;
    }
    if(result.errors){renderPreview(result);focus('lc-auto-preview');return}
    await intake('check',{});
    check(draft?.text===d.text&&draft?.questionFile===d.questionFile&&draft?.answerFile===d.answerFile&&
      draft?.reviewed===d.reviewed&&draft?.reviewIds===d.reviewIds,'输入已更新，请核对后重新开始。');
    check(!d.files||!fallback,unavailable);
    if(d.files&&d.reviewed&&d.scope==='some'){
      const ids=new Set(result.questions.map(q=>q.caseId));
      check(lines(d.reviewIds).every(id=>ids.has(id)),'审核范围中包含本批不存在的题号，请检查前导零。');
    }
    const plan=d.files?{answerFile:d.answerFile,reviewed:d.reviewed,scope:d.scope,reviewIds:d.reviewIds}:null;
    await execute('autoStart',body(d,result.questions),plan);
  }
  function locate(line){
    const el=$('lc-auto-text'),rows=el.value.split('\n');
    const offset=rows.slice(0,line-1).reduce((sum,v)=>sum+v.length+1,0);
    el.focus();el.setSelectionRange(offset,offset+(rows[line-1]?.length||0));
    el.scrollTop=(line-2)*parseFloat(getComputedStyle(el).lineHeight);
  }
  async function handle(action,opts){
    const index=Number(opts.index);
    switch(action){
      case 'autoFiles':
        if(!draft.files&&fallback)throw Error(unavailable);
        draft.files=!draft.files;
        draft.reviewed=false;draft.answerFile=null;
        redraw(null);return;
      case 'autoPreview':return inspect();
      case 'autoOne':return inspect('one');
      case 'autoLines':return inspect('lines');
      case 'autoFile':return $('lc-auto-'+opts.for).click();
      case 'autoLocate':return locate(Number(opts.line));
      case 'autoNew':if(!await discard())return;close();break;
      case 'autoHistory':tasks=(await request('autoList')).tasks;list=true;listPage=0;break;
      case 'autoBack':list=false;break;
      case 'autoListPage':listPage=Number(opts.page);break;
      case 'autoOpen':if(!await discard())return;await load(tasks[index]);break;
      case 'autoDelete':{
        const t=tasks[index];
        if(!await confirmAction('删除此自动任务？','将撤回本任务贡献的知识，并移除本机任务和待审内容。其他来源的证据保留。','确认删除',true))return;
        await request('autoDelete',idOf(t));
        await intake('discard',{taskId:t.taskId});
        if(task?.taskId===t.taskId)close();
        tasks=(await request('autoList')).tasks;listPage=0;list=true;
        await refresh();break;
      }
      case 'autoSupplement':draft=fresh(task);redraw('lc-auto-text');return;
      case 'autoPending':
        if(!await discard())return;
        draft={...fresh(task),editPending:true,text:await intake('pending',intakeData())};
        redraw('lc-auto-text');await inspect();return;
      case 'autoAmend':{
        if(!await discard())return;
        const e=task.entries[index];
        const text=await intake('amend',{caseId:e.caseId,units:e.answer.expectedUnits});
        draft={...fresh(task),text,replace:true};
        redraw('lc-auto-text');await inspect();return;
      }
      case 'autoClose':if(!await discard())return;draft=null;attachment=null;break;
      case 'autoResume':
      case 'autoRetry':
      case 'autoContinue':return execute(action);
      case 'autoExclude':
        if(await confirmAction('锁定失败范围？','已失败的预测将排除在严格对照外，锁定后不能重新作答。','锁定并继续'))return execute(action);
        return;
      case 'autoSkipLearning':
        if(await confirmAction('冻结当前范围并开始评估？','缺答与未审核内容将跳过。之后补交答案不会重跑本次盲测。','冻结并评估'))
          return execute('autoGrade',{skipLearning:true});
        return;
      case 'autoSkipEvaluation':
        if(await confirmAction('先完成已审核范围？','未评分部分无法验证新题改善，之后可以补交答案。','继续'))
          return execute('autoScore',{skipEvaluation:true});
        return;
      case 'autoRollback':
        if(await confirmAction('回滚本次学习？','只撤回本任务贡献的知识。保留其他来源和本次对照记录。','回滚本次学习',true))return execute(action);
        return;
      case 'autoWithdraw':
        if(await confirmAction('撤回本题审核？','撤回该题贡献的证据。首答仍保留，可重新补交。','撤回',true))
          return execute(action,{caseId:task.entries[index].caseId});
        return;
      case 'autoPage':page=Number(opts.page);redraw('lc-auto-rows');return;
      case 'autoKnowledge':filter='facts';issues=false;page=0;redraw('lc-auto-rows');return;
      case 'autoExport':
        saveBlob(new Blob([JSON.stringify(anonymousReport(task,vault),null,2)],{type:'application/json'}),
          'MTM-自动任务汇总-'+new Date().toISOString().slice(0,10)+'.json');
        toast('已导出匿名统计');return;
      default:return;
    }
    redraw();
  }
  function toggle(el){
    if(el.matches('.lc-auto-settings')&&draft)draft.settings=el.open;
    if(el.open&&el.dataset.autoIndex!==undefined&&el.childElementCount===1){
      el.insertAdjacentHTML('beforeend',entryAudit(task,Number(el.dataset.autoIndex)));
    }
  }
  return {initialize,markup,mounted,edit,change,addFile,submit,handle,toggle};
}
