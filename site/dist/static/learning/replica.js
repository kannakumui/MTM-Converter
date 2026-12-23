// A small, independent outbox and inbox. The learning database, model cache
// and user-entered reference answers never migrate with this schema.
import * as db from './store.js';
import {makeShare,shareId,syncPage,payloadJSON,MAX_CHANGES} from './remote.js';

const key='mtm-converter:personal-sync:1';
const prefs=()=>({enabled:false,account:null,cursor:0,updatedAt:null,error:'',revision:0});
const equal=(a,b)=>!!a&&!!b&&a.state===b.state&&payloadJSON(a.payload)===payloadJSON(b.payload);
const sourceKey=({batchId,caseId})=>JSON.stringify([batchId,caseId]);
const sourcesOf=list=>list.map(({batchId,caseId})=>({batchId,caseId}));
const union=(a=[],b=[])=>[...new Map([...a,...b].map(s=>[sourceKey(s),s])).values()];
const ensure=(ok,message='同步记录已变化，请刷新后重试。')=>{if(!ok)throw Error(message)};
const stores=['settings','records'];
let opening;
function open(){
  if(opening)return opening;
  opening=new Promise((resolve,reject)=>{
    const request=indexedDB.open(key,1);
    request.onupgradeneeded=()=>stores.forEach(name=>request.result.createObjectStore(name));
    request.onerror=()=>reject(Error('无法打开本机同步记录。'));
    request.onsuccess=()=>{
      const database=request.result;
      database.onversionchange=()=>{database.close();opening=undefined};
      resolve(database);
    };
  }).catch(e=>{opening=undefined;throw e});
  return opening;
}

async function transaction(read,callback){
  const database=await open();
  return new Promise((resolve,reject)=>{
    const tx=database.transaction(stores,read?'readonly':'readwrite');
    const settings=tx.objectStore(stores[0]),items=tx.objectStore(stores[1]);
    let error,result;
    tx.onabort=()=>reject(error||Error('同步记录保存失败，请检查浏览器存储空间。'));
    tx.oncomplete=()=>resolve(result);
    const q=settings.get('config'),r=read?items.getAll():null;
    function handle(){
      if(q.readyState!=='done'||(r&&r.readyState!=='done'))return;
      try{result=callback(q.result||prefs(),r?.result,settings,items)}
      catch(e){error=e;tx.abort()}
    }
    q.onsuccess=handle;
    if(r)r.onsuccess=handle;
  });
}
export const snapshot=()=>transaction(true,(config,items)=>({config,map:new Map(items.map(r=>[r.id,r]))}));
async function persist(s,rows=[]){
  const revision=s.config.revision+1;
  await transaction(false,(current,_,meta,store)=>{
    ensure(current.revision===s.config.revision,'另一个标签页更新了同步记录，请刷新重试。');
    for(const row of rows)store.put(row,row.id);
    meta.put({...s.config,revision},'config');
  });
  s.config.revision=revision;
}

// Only enumerate synthetic learning batches on user request or to avoid
// duplicating a newly received question. Blind/evaluation answers stay closed.
export async function localChoices(){
  const items=[];
  for(const b of await db.listBatches()){
    if(b.sourceType!=='synthetic'||b.purpose!=='learn'||b.imported||b.sharedId||b.recheckedFrom)continue;
    const pack=await db.loadBatch(b.batchId);
    if(!pack)continue;
    for(const e of pack.entries){
      if(pack.batch.withdrawnCaseIds?.includes(e.caseId))continue;
      let payload;
      try{payload=makeShare(pack.batch,e)}catch{continue}
      items.push({batchId:b.batchId,caseId:e.caseId,id:await shareId(payload.question),state:'active',payload});
    }
  }
  return items;
}
// A user can authorize a whole page from one learning batch. Decode a
// contiguous batch once per pass, release it before any network operation,
// and always start a fresh pass before upload (including offline retries).
function sourceReader(){
  let current;
  return async id=>{
    if(current?.id!==id){
      const pack=await db.loadBatch(id);
      current={id,batch:pack?.batch,entries:new Map((pack?.entries||[]).map(e=>[e.caseId,e]))};
    }
    return current;
  };
}
function draft(record,baseVersion,sources){
  return {id:record.id,baseVersion,state:record.state,payload:record.payload,sources};
}
const entry=id=>({id,head:null,pending:null,conflict:false,toApply:false,sources:[],knowledgeIds:[],note:''});
function stage(s,row,record,sources){
  row.pending=draft(record,row.head?.version||0,sources);
  row.conflict=false;
  row.error='';
  row.toApply=false;
  s.map.set(row.id,row);
}
async function update(s,command){
  const {type,id}=command;
  if(type==='enable'||type==='disable'){
    s.config.enabled=type==='enable';
    s.config.error='';
    await persist(s);
    return;
  }
  ensure(s.config.enabled,'当前为本机学习模式。');
  if(type==='offer'){
    ensure(s.config.account,'请先同步个人库以核对登录身份。');
    const changed=new Set(),read=sourceReader();
    for(const selected of command.choices){
      const {batchId,caseId}=selected;
      const pack=await read(batchId);
      ensure(pack.batch&&!pack.batch.sharedId&&!pack.batch.withdrawnCaseIds?.includes(caseId));
      const payload=makeShare(pack.batch,pack.entries.get(caseId));
      ensure(equal(selected,{state:'active',payload}) && selected.id===await shareId(payload.question));
      const row=s.map.get(selected.id)||entry(selected.id);
      ensure(!row.conflict&&!row.toApply&&!row.error,'请先处理原记录的冲突或校验问题。');
      if(row.pending||changed.has(row))ensure(equal(row.pending,selected),'同一原文有多个版本，请只选择一个。');
      const refs=union(row.pending?.sources, [{batchId,caseId}]);
      stage(s,row,selected,refs);
      changed.add(row);
    }
    await persist(s,changed);
  }else if(type==='resolve'){
    const row=s.map.get(id);
    ensure(row?.conflict&&row.head?.version===command.version&&row.pending);
    if(command.mine){
      row.pending.baseVersion=row.head.version;
      row.toApply=false;
    }else{
      row.previousSources=union(row.previousSources,union(row.sources,row.pending.sources));
      // A remotely chosen head is re-audited. Only sources whose exact payload
      // matches that head can be retained as current references.
      const choices=row.head.state==='active'?(await localChoices()).filter(c=>c.id===id&&equal(c,row.head)):[];
      row.sources=sourcesOf(choices);
      row.toApply=true;
      row.pending=null;
    }
    row.conflict=false;
    await persist(s,[row]);
  }else if(type==='remove'||type==='changed'){
    const changed=[];
    for(const row of s.map.values()){
      if(type==='remove'){
        if(row.id!==id)continue;
        ensure(!row.conflict&&row.head?.version===command.version);
      }else if(!(command.batchId&&union(row.sources,row.pending?.sources).some(src=>src.batchId===command.batchId&&(!command.caseIds||command.caseIds.includes(src.caseId)))
        ||command.knowledgeId&&row.knowledgeIds.includes(command.knowledgeId)))continue;
      const state=command.deleted?'deleted':'disabled';
      if((row.pending||row.head)?.state==='deleted'||(row.pending||row.head)?.state===state)continue;
      if(row.conflict){
        // A local deletion revokes permission to upload even during conflict.
        row.pending=draft({id:row.id,state,payload:null},row.pending.baseVersion,row.pending.sources);
      }else stage(s,row,{id:row.id,state,payload:null},union(row.sources,row.pending?.sources));
      changed.push(row);
    }
    if(changed.length)await persist(s,changed);
  }
}

function receive(s,record,choices){
  const row=s.map.get(record.id)||entry(record.id);
  if(row.head&&row.head.version>record.version)return row;
  const fresh=!row.head, change=fresh||row.head.version!==record.version;
  row.head=record;
  if(row.pending){
    if(equal(row.pending,record)){
      row.previousSources=union(row.previousSources,row.sources);
      row.sources=row.pending.sources;
      row.pending=null;
      row.conflict=false;
      row.toApply=true;
    }else if(record.version>row.pending.baseVersion){
      row.conflict=true;
      row.toApply=false;
    }
  }else if(change){
    row.previousSources=union(row.previousSources,row.sources);
    row.sources=[];
    row.toApply=true;
    if(record.state==='active'){
      const local=choices.filter(c=>c.id===record.id);
      const matching=local.filter(c=>equal(c,record));
      const other=local.filter(c=>!equal(c,record)&&!row.previousSources.some(r=>sourceKey(r)===sourceKey(c)));
      row.sources=sourcesOf(matching);
      if(other.length){
        // An unshared local answer must never become an outgoing write
        // without explicit resolution and consent.
        row.pending=draft(other[0],record.version,sourcesOf(other.filter(c=>equal(c,other[0]))));
        row.conflict=true;
        row.toApply=false;
      }
    }
  }
  row.error='';
  s.map.set(row.id,row);
  return row;
}

async function revalidateOutbox(s,signal){
  const read=sourceReader(),changed=[];
  for(const row of s.map.values()){
    if(!row.pending||row.conflict||row.pending.state!=='active')continue;
    signal?.throwIfAborted();
    const allowed=[];
    for(const src of row.pending.sources){
      const b=await read(src.batchId);
      if(!b.batch||b.batch.sharedId||b.batch.withdrawnCaseIds?.includes(src.caseId))continue;
      try{
        const payload=makeShare(b.batch,b.entries.get(src.caseId));
        if(equal({state:'active',payload},row.pending))allowed.push(src);
      }catch{/* An expired authorization cannot be promoted into a new write. */}
    }
    if(!allowed.length){
      row.pending=null;
      row.error='本机来源已撤回或已变化，取消上传。';
    }else if(allowed.length===row.pending.sources.length)continue;
    else row.pending.sources=allowed;
    changed.push(row);
  }
  if(changed.length)await persist(s,changed);
}

async function drain(s,{fetcher,signal,apply,onChange}){
  let choices;
  await revalidateOutbox(s,signal);
  let more=true;
  while(more){
    signal?.throwIfAborted();
    const {cursor,account}=s.config;
    const changes=account?[...s.map.values()].filter(r=>r.pending&&!r.conflict)
      .slice(0,MAX_CHANGES).map(({pending:{sources,...wire}})=>wire):[];
    const page=await syncPage({account,cursor,changes,fetcher,signal});
    ensure(!page.conflicts.some(r=>r.version<=s.map.get(r.id)?.pending?.baseVersion),
      '共享库版本异常，已暂停写入。');
    const updated=new Map();
    for(const record of [...page.accepted,...page.conflicts,...page.records]){
      const r=s.map.get(record.id);
      if(!r?.pending&&record.state==='active'&&record.version!==(r?.head?.version||0))choices??=await localChoices();
      const row=receive(s,record,choices||[]);
      updated.set(row.id,row);
    }
    Object.assign(s.config,{cursor:page.cursor,account:page.account,error:''});
    // Persist inbox and cursor in ONE transaction before doing expensive work.
    await persist(s,updated.values());
    more=page.hasMore||[...s.map.values()].some(r=>r.pending&&!r.conflict);
  }
  let modified=false;
  try{
    for(const row of s.map.values()){
      if(!row.toApply||row.conflict||row.pending)continue;
      signal?.throwIfAborted();
      try{
        const {id,state,payload,version}=row.head;
        const result=await apply({id,state,payload,version,sources:row.sources,previousSources:row.previousSources||[]});
        row.sources=result.sources;
        row.knowledgeIds=result.knowledgeIds;
        row.note=result.note||'';
        modified||=result.changed;
        row.toApply=false;
        row.previousSources=[];
        row.error='';
      }catch(e){
        row.error=e.message||'本机校验失败';
      }
      await persist(s,[row]);
    }
  }finally{if(modified)onChange?.()}
  s.config.updatedAt=Date.now();
  await persist(s);
}

let last=Promise.resolve();
export function runSync(command={},ctx={}){
  const sync=async()=>{
    const s=await snapshot();
    if(command.type)await update(s,command);
    if(!s.config.enabled||ctx.localOnly)return s;
    try{await drain(s,ctx)}
    catch(error){
      s.config.error=error.name==='AbortError'?'同步已暂停，保留未完成的记录。':error.message;
      await persist(s);
      throw error;
    }
    return s;
  };
  // Serialize across tabs where Web Locks is available. A persisted revision
  // and server-side compare-and-set protect browsers without that facility.
  const task=()=>globalThis.navigator?.locks?.request?
    navigator.locks.request(key,sync):sync();
  last=last.catch(()=>{}).then(task);
  return last;
}
