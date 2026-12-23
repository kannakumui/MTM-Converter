// One local parser, separate from the inference worker, its backups, logs and
// synchronization paths. Files are passed here only when the gate is open.
import {answers,answerRows,answerText,questions,part,sameAnswer,submission} from './batch-intake.js?v=112';
import {checkPrivacy} from '../learning/backup.js';

const stores=['index','learn','holdout','pending'];
const conflict='待审内容已在其他页面更新，请重新打开任务后继续。';
const noVault='当前浏览器无法使用本机答案存储，请允许 IndexedDB 并检查可用空间。';
const check=(ok,msg)=>{if(!ok)throw Error(msg)};
let connection;
function open(){
  if(!connection)connection=new Promise((resolve,reject)=>{
    const request=indexedDB.open('mtm-intake-112',1);
    request.onupgradeneeded=()=>stores.forEach(name=>request.result.createObjectStore(name));
    request.onerror=request.onblocked=()=>reject(Error(noVault));
    request.onsuccess=()=>{
      const db=request.result;
      db.onversionchange=()=>{db.close();connection=null};
      resolve(db);
    };
  });
  return connection;
}
async function access(id,names,fn,write=false){
  const db=await open();
  return new Promise((resolve,reject)=>{
    const tx=db.transaction(names,write?'readwrite':'readonly');
    const values={};
    let result,remaining=names.length;
    tx.oncomplete=()=>resolve(result);
    tx.onabort=()=>reject(tx.error||Error(noVault));
    for(const name of names){
      const request=tx.objectStore(name).get(id);
      request.onsuccess=()=>{
        values[name]=request.result??(name==='index'?{rev:0}:[]);
        if(--remaining)return;
        try{result=fn(values,tx)}
        catch(error){reject(error);tx.abort()}
      };
    }
  });
}
const count=rows=>new Set(rows.map(r=>r.x[0])).size;
function replace(values,tx,id){
  const {learn,holdout,pending}=values;
  const index={rev:values.index.rev+1,learn:count(learn),holdout:count(holdout),
    pending:pending.length,unreviewed:count(pending.filter(r=>!r.invalid)),
    invalid:pending.filter(r=>r.invalid).length,
    pendingIds:[...new Set(pending.filter(r=>r.role).map(r=>r.x[0]))]};
  values.index=index;
  for(const name of stores){
    const store=tx.objectStore(name);
    if(name==='index'||values[name].length)store.put(values[name],id);
    else store.delete(id);
  }
  return index;
}
function save(data,parsed){
  const {taskId,rev}=data;
  const {queues,keys}=parsed;
  checkPrivacy(queues);
  return access(taskId,stores,(values,tx)=>{
    check(values.index.rev===rev,conflict);
    const changed=new Set(keys);
    const known=new Map(data.entries.map(e=>[e.caseId,part(e.role)]));
    for(const kind of ['learn','holdout']){
      const next=new Set(queues[kind].map(r=>r.x[0]));
      for(const id of next)check(known.get(id)===kind,'答案分区不一致，已停止提交。');
      values[kind]=values[kind].filter(r=>!next.has(r.x[0])).concat(queues[kind]);
    }
    const carried=data.editPending?[]:values.pending.filter(r=>!changed.has(JSON.stringify(r.x.slice(0,2))));
    values.pending=carried.concat(queues.pending);
    return replace(values,tx,taskId);
  },true);
}
function ready(data,kind){
  check(kind==='learn'?data.canSubmit:kind==='holdout'&&data.canScore,
    '对应分区的全部预测尚未冻结，答案仍在本机封存。');
  const allowed=new Map(data.entries.filter(e=>part(e.role)===kind&&!e.excluded).map(e=>[e.caseId,e.reviewRevision||0]));
  return access(data.taskId,['index',kind],values=>{
    check(values.index.rev===data.rev,conflict);
    const rows=values[kind];
    check(rows.length&&rows.every(r=>allowed.has(r.x[0])),'分区或审核范围不一致，已停止提交。');
    check(rows.every(r=>allowed.get(r.x[0])===r.revision),'部分审核答案已修订，请重新核对本次提交范围。');
    return submission(rows);
  });
}
function confirmSaved(data){
  const entries=new Map(data.entries.map(e=>[e.caseId,e]));
  return access(data.taskId,stores,(values,tx)=>{
    check(values.index.rev===data.rev,conflict);
    let changed=false;
    for(const kind of ['learn','holdout']){
      const sets=new Map();
      for(const r of values[kind]){
        if(!sets.has(r.x[0]))sets.set(r.x[0],[]);
        sets.get(r.x[0]).push(r);
      }
      for(const [id,rows] of sets){
        const entry=entries.get(id);
        if(!entry||part(entry.role)!==kind)continue;
        if(sameAnswer(entry,rows))sets.delete(id);
        else if(rows.some(r=>r.revision!==(entry.reviewRevision||0))){
          // A different tab amended or withdrew this answer. No stale consent
          // can overwrite that revision. Keep the actual rows for re-review.
          for(const row of rows)values.pending.push({...row,role:entry.role,invalid:false});
          sets.delete(id);
        }else continue;
        changed=true;
      }
      values[kind]=[...sets.values()].flat();
    }
    return changed?replace(values,tx,data.taskId):values.index;
  },true);
}
export async function handle(op,data){
  const {taskId,rev}=data;
  if(op==='questions')return questions(data);
  if(op==='preview')return answers(data);
  if(op==='amend')return answerText(answerRows(data.caseId,data.units));
  check(typeof indexedDB!=='undefined',noVault);
  if(op==='check'){await open();return true}
  check(taskId,'任务尚未保存。');
  switch(op){
    case 'read':return access(taskId,['index'],v=>v.index);
    case 'pending':
      check(data.canSubmit||data.canScore,'请先完成当前阶段的预测。');
      return access(taskId,['pending','index'],v=>{
        check(v.index.rev===rev,conflict);
        return answerText(v.pending);
      });
    case 'seal':{
      const parsed=await answers({...data,commit:true});
      const index=await save(data,parsed);
      return {index,result:parsed.result};
    }
    case 'ready':return ready(data,data.kind);
    case 'ack':return confirmSaved(data);
    case 'discard':
      return access(taskId,stores,(_,tx)=>stores.forEach(k=>tx.objectStore(k).delete(taskId)),true);
    default:throw Error('未知的本地配对操作。');
  }
}
if(typeof self!=='undefined'&&typeof document==='undefined')self.onmessage=async({data:{id,op,data}})=>{
  try{self.postMessage({id,result:await handle(op,data)})}
  catch(error){
    const message=error.name==='QuotaExceededError'?'本机空间不足，请清理可用空间后重试。':
      error.name==='SecurityError'?noVault:error.message||'本机配对未完成。';
    self.postMessage({id,error:message});
  }
};
