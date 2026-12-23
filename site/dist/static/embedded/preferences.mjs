import {policy,samePolicy} from './config.mjs';

const key='mtm:device:191';
let temporary;
function read(){
  try{return temporary??JSON.parse(localStorage.getItem(key)||'null')}catch{return temporary}
}
export function currentDevice(){return policy(read()?.device)}
export function lastTest(){
  const record=read(), test=record?.test;
  if(!test || !Array.isArray(test.results) || test.results.length>10 ||
      !samePolicy(policy(record.device),test.winner) ||
      test.results.some(r=>!r?.config||!samePolicy(policy(r.config),r.config)))return null;
  return test;
}
export function persistDevice(settings,test=null){
  const device=policy(settings);
  const record={device,test};
  try{
    localStorage.setItem(key,JSON.stringify(record));
    temporary=undefined;
    return true;
  }catch{
    // Never keep an obsolete GPU selection after a failed local save.
    temporary=record;
    try{localStorage.removeItem(key)}catch{}
    return false;
  }
}
export function watchDevice(fn){
  globalThis.addEventListener?.('storage',e=>{
    if(e.key!==key && e.key!==null)return;
    temporary=undefined;
    fn(currentDevice());
  });
}
