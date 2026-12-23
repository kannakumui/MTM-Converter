// Same-origin personal learning endpoint. Only Sites supplies identity.
// The public account fingerprint binds a local queue; it never authorizes it.
import {digest} from '../dist/static/learning/backup.js';
import {checkRequest, payloadJSON, SHARE_SCHEMA, MAX_BODY, PAGE_SIZE} from '../dist/static/learning/remote.js';

function reply(body,status=200) {
  return Response.json(body,{status,headers:{
    'Cache-Control':'private, no-store',
    'Cross-Origin-Resource-Policy':'same-origin',
    'X-Content-Type-Options':'nosniff',
    ...(status===405 && {'Allow':'POST'})
  }});
}
const fail = (status,code)=>reply({code},status);

// Bound streamed as well as fixed-length inputs before parsing any JSON.
async function readBody(request) {
  const large=()=>Object.assign(new Error(),{code:'TOO_LARGE'});
  if (Number(request.headers.get('Content-Length'))>MAX_BODY) throw large();
  const reader=request.body.getReader();
  const utf8=new TextDecoder('utf-8',{fatal:true});
  let size=0,text='';
  while (true) {
    const chunk=await reader.read();
    if (chunk.done) break;
    size+=chunk.value.byteLength;
    if (size>MAX_BODY) {
      await reader.cancel();
      throw large();
    }
    text+=utf8.decode(chunk.value,{stream:true});
  }
  return JSON.parse(text+utf8.decode());
}

// A single D1 batch serializes the per-owner sequence allocation, each
// conditional write and the resulting heads/page. A head moves to a newer
// sequence when changed. Deletion erases its content but keeps the version
// and sequence so an old/offline writer cannot accidentally recreate it.
const createSQL=`
  INSERT INTO learning_sync(owner,id,version,seq,state,payload,updated_at)
  SELECT ?,?,1,COALESCE(MAX(seq),0)+1,?,?,? FROM learning_sync WHERE owner=?
  ON CONFLICT(owner,id) DO NOTHING`;
const updateSQL=`
  UPDATE learning_sync SET version=version+1,
    seq=(SELECT COALESCE(MAX(seq),0)+1 FROM learning_sync WHERE owner=?),
    state=?,payload=?,updated_at=?
  WHERE owner=? AND id=? AND version=? AND (state<>? OR payload IS NOT ?)`;
const selectSQL=`SELECT id,version,seq,state,payload,updated_at AS updatedAt
  FROM learning_sync WHERE owner=?`;
const decode=row=>({...row,payload:row.payload===null?null:JSON.parse(row.payload)});

async function sync(db,owner,{changes,cursor}) {
  const now=Date.now();
  const proposals=changes.map(change=>({...change,payload:change.payload===null?null:payloadJSON(change.payload)}));
  const statements=proposals.map(({id,baseVersion,state,payload})=>baseVersion===0
    ? db.prepare(createSQL).bind(owner,id,state,payload,now,owner)
    : db.prepare(updateSQL).bind(owner,state,payload,now,owner,id,baseVersion,state,payload));
  if (changes.length) {
    const slots=changes.map(()=>'?').join(',');
    statements.push(db.prepare(selectSQL+' AND id IN ('+slots+')').bind(owner,...changes.map(c=>c.id)));
  }
  statements.push(db.prepare(selectSQL+' AND seq>? ORDER BY seq LIMIT ?').bind(owner,cursor,PAGE_SIZE+1));
  const result=await db.batch(statements);
  if (result.some(r=>r.success===false)) throw new Error();
  const rows=result.pop().results;
  const accepted=[],conflicts=[];
  if (proposals.length) {
    const heads=new Map(result.pop().results.map(r=>[r.id,r]));
    for (const {id,state,payload} of proposals) {
      const head=heads.get(id);
      if (!head) return fail(409,'MISSING_RECORD');
      // A dropped response followed by a retry is an acknowledgement only
      // when the persisted content is identical. Never rebase a stale edit.
      const target=head.state===state && head.payload===payload ? accepted : conflicts;
      target.push(decode(head));
    }
  }
  const records=rows.slice(0,PAGE_SIZE).map(decode);
  return reply({account:owner,cursor:records.at(-1)?.seq ?? cursor,
    hasMore:rows.length>PAGE_SIZE,records,accepted,conflicts});
}

export async function handleSync(request,env) {
  const url=new URL(request.url),headers=request.headers;
  if (url.pathname!=='/api/learning-sync' || url.search) return fail(404,'INVALID');
  if (request.method!=='POST') return fail(405,'INVALID');
  const uid=headers.get('oai-authenticated-user-id')?.trim();
  if (!uid || uid.length>512 || /[\s,]/.test(uid)) return fail(401,'AUTH_REQUIRED');
  const site=headers.get('Sec-Fetch-Site');
  if (headers.get('Origin')!==url.origin || (site!==null && site!=='same-origin') ||
      headers.get('X-MTM-Sync')!==SHARE_SCHEMA) return fail(403,'ORIGIN');
  if (headers.get('Content-Type')?.split(';')[0].trim().toLowerCase()!=='application/json')
    return fail(415,'INVALID');
  const owner=await digest(['mtm-personal-learning/1',uid]);
  let body;
  try {
    body=await readBody(request);
    if (body?.account!=null && body.account!==owner) return fail(409,'ACCOUNT_MISMATCH');
    await checkRequest(body);
  } catch (error) {
    return error?.code==='TOO_LARGE' ? fail(413,'TOO_LARGE') : fail(400,'INVALID');
  }
  try {
    return await sync(env.DB,owner,body);
  } catch {
    // Never echo DB, authentication or request details to a client or log.
    return fail(503,'UNAVAILABLE');
  }
}
