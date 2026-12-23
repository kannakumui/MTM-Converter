// V1.6 kept these growing lists alongside small localStorage settings.
// Move the working copies to IDB. The original lists are retained for recovery,
// and the learning ledger imports them independently without granting approval.
let database;
const key='mtm:corrections:1';
const rescue='mtm:corrections:retry';
let feedback=[];
export const logs=()=>feedback;
function connect(){
  return database??=new Promise((resolve,reject)=>{
    const req=indexedDB.open('mtm-converter:library',1);
    req.onupgradeneeded=()=>req.result.createObjectStore('lists');
    req.onblocked=()=>reject(Error('旧标签页仍在使用资料库'));
    req.onerror=()=>reject(req.error);
    req.onsuccess=()=>{
      const db=req.result;
      db.onversionchange=()=>{db.close();database=null};
      resolve(db);
    };
  }).catch(err=>{database=null;throw err});
}

async function access(name, value){
  const db=await connect();
  return new Promise((resolve,reject)=>{
    const read=value===undefined;
    const tx=db.transaction('lists',read?'readonly':'readwrite');
    const store=tx.objectStore('lists');
    const r=read?store.get(name):store.put(value,name);
    tx.oncomplete=()=>resolve(r.result);
    tx.onabort=()=>reject(tx.error);
  });
}

export async function recover(settings){
  let old=[];
  try {old=JSON.parse(localStorage.getItem(key)||'[]')} catch { /* try IDB next */ }
  feedback=Array.isArray(old)?old:[];
  const [saved,examples]=await Promise.all([access('feedback'),access('examples')]);
  let pending=null;
  try{pending=JSON.parse(localStorage.getItem(rescue))}catch{}
  if(Array.isArray(pending)){
    feedback=pending;
    await access('feedback',feedback);
    try{localStorage.removeItem(rescue)}catch{}
  }else if(Array.isArray(saved))feedback=saved;
  else if(feedback.length)await access('feedback',feedback);
  if(Array.isArray(examples) && (settings.libraryVersion===1 || !settings.examples?.length)){
    settings.examples=examples;
  }else if(settings.examples?.length){
    await access('examples',settings.examples);
  }
  return settings;
}

export async function saveSettings(key, settings){
  const {examples,...config}=settings;
  // Finish the IDB write before moving the tiny settings pointer.
  try{
    await access('examples',examples);
    localStorage.setItem(key,JSON.stringify({...config,libraryVersion:1}));
  }catch{
    localStorage.setItem(key,JSON.stringify(settings));
  }
}
export function feedbackUpdate(list, onerror){
  feedback=list;
  return access('feedback',list).then(()=>{
    try{localStorage.removeItem(rescue)}catch{}
  }).catch(()=>{
    // Don't silently overwrite the only recoverable copy on a quota error.
    try {localStorage.setItem(rescue,JSON.stringify(list))}catch{}
    onerror('浏览器资料库写入失败，请导出修正记录并检查存储空间。');
  });
}
