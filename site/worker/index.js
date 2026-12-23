import {handleSync} from './shared.js';
import intake from '../dist/static/bank/intake.worker.mjs';
import page from '../dist/index.html';
import engine from '../dist/static/engine.worker.js';
import inference from '../dist/static/embedded/model.worker.mjs';

const workers=new Map([
  ['/static/engine.worker.js',engine],
  ['/static/bank/intake.worker.mjs',intake],
  ['/static/embedded/model.worker.mjs',inference]
]);

// Isolate top-level documents on their first navigation, after Sites auth.
// Embedded previews cannot force their parent into isolation. Keep an in-place
// fallback and an explicit compatibility link, never a redirect or new origin.
// All worker entry points must inherit the page's embedder policy.
function local(body,script,isolated,head){
  const headers=new Headers({
    'Content-Type':(script?'text/javascript':'text/html')+'; charset=utf-8',
    'Cache-Control':'private, no-cache',
    'X-Content-Type-Options':'nosniff',
    'Referrer-Policy':'no-referrer',
    'Cross-Origin-Resource-Policy':'same-origin'
  });
  if(!script)headers.set('Vary','Sec-Fetch-Dest');
  if(isolated){
    headers.set('Cross-Origin-Embedder-Policy','require-corp');
    if(!script)headers.set('Cross-Origin-Opener-Policy','same-origin');
  }
  return new Response(head?null:body,{headers});
}
export default {
  async fetch(request,env){
    const path=new URL(request.url).pathname;
    if(path==='/api/learning-sync')return handleSync(request,env);
    if(!['GET','HEAD'].includes(request.method))return new Response(null,{status:405,headers:{Allow:'GET, HEAD'}});
    const head=request.method==='HEAD';
    if(path==='/'||path==='/index.html'||path==='/cpu'||path==='/compat'){
      const embedded=['iframe','frame','fencedframe'].includes(request.headers.get('Sec-Fetch-Dest'));
      return local(page,false,path!=='/compat'&&!embedded,head);
    }
    if(workers.has(path))return local(workers.get(path),true,true,head);
    // Assets handled directly by the platform may never reach this handler.
    if(env.ASSETS?.fetch)return env.ASSETS.fetch(request);
    return new Response('资源不存在',{status:404});
  }
};
