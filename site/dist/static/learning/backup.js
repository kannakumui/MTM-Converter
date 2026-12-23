// Data-only boundary for local learning archives. Never import executable
// policies, AI settings, prompts or an active version pointer from a backup.
export const SCHEMA = 'mtm-learning-backup/1';
export const KINDS = ['all', 'tests', 'training', 'evaluation'];
export const PHASES = ['ready','testing','paused','tested','grading','graded','learning','done'];
const ID = /^[A-Za-z0-9一-鿿][A-Za-z0-9一-鿿_.-]{0,95}$/;
const TYPES = ['synthetic', 'production'];
const GRADES = ['verified','reference','quarantine','insufficient','unmatched','runtime'];
const PII = /^(?:api[_-]?key|session[_-]?key|(?:(?:access|refresh|auth|id|session|api|bearer)[_-]?)?token|authorization|cookie|credential[s]?|password|secret|privateKey|baseURL|provider|prompt|messages|request|settings)$/i;
const CREDENTIAL = /(?:\bBearer\s+\S{12,}|\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}|(?:api_?key|access_token|refresh_token)\s*[:=]\s*\S{12,})/i;
const record = x => !!x && typeof x === 'object' && !Array.isArray(x);
const natural = n => Number.isSafeInteger(n) && n >= 0;
const nonempty = s => typeof s === 'string' && !!s.trim();
const validCase = s => nonempty(s) && s.length<=32767 && s===s.trim() && !/[\x00-\x1f]/.test(s);
const validID = s => typeof s === 'string' && ID.test(s) && !(s in Object.prototype) && s!=='prototype';
const arrayOf = (arr, fn) => Array.isArray(arr) && arr.every(fn);
const codeList = a=>arrayOf(a,nonempty);
const resultRow = row=>record(row) && ['candidates','semanticActionIds','ruleIds'].every(
  k=>row[k]==null || codeList(row[k])
);

export function ensure(ok, message='学习数据格式无效') {
  if (!ok) throw new Error(message);
}

export function unique(rows, key, label) {
  ensure(Array.isArray(rows), label + '应为列表');
  const map = new Map();
  for (const row of rows) {
    ensure(record(row), label + '格式无效');
    const id = key(row);
    ensure(id != null && !map.has(id), label + '缺少编号或编号重复');
    map.set(id, row);
  }
  return map;
}

// Reject credentials rather than changing source evidence, including on JSONL export.
export function checkPrivacy(data, depth=0) {
  ensure(depth < 64, '学习数据嵌套过深');
  if (typeof data === 'string') {
    ensure(!CREDENTIAL.test(data), '学习数据中含疑似密钥，请移除后再试');
  } else if (Array.isArray(data)) {
    for (const x of data) checkPrivacy(x, depth + 1);
  } else if (record(data)) {
    for (const key of Object.keys(data)) {
      const word = key==='token' && typeof data[key]==='string' && data[key].length<=16
        && ['span','start','verb','lemma','concept','partOfSpeech'].some(k=>Object.hasOwn(data,k));
      ensure(!['__proto__','constructor','prototype'].includes(key) && (word || !PII.test(key)),
        '学习数据含不允许的设置、密钥或保留字段');
      checkPrivacy(data[key], depth + 1);
    }
  } else {
    ensure(data == null || typeof data === 'boolean' || Number.isFinite(data), '学习数据含无效值');
  }
}

export function checkBatch(b) {
  ensure(record(b) && validID(b.batchId) && ['learn','eval'].includes(b.purpose)
    && ['local','embedded'].includes(b.mode) && PHASES.includes(b.phase)
    && [...TYPES,'mixed'].includes(b.sourceType) && nonempty(b.fingerprint)
    && nonempty(b.ruleVersion) && nonempty(b.ruleHash)
    && !['answer','answers','judgement','expectedUnits','correctedResult'].some(k=>Object.hasOwn(b,k))
    && natural(b.count) && b.count > 0 && natural(b.knowledgeVersion), '批次、用途或版本不完整');
}

export function checkQuestion(b, e) {
  const q = e.question;
  ensure(record(q) && validCase(e.caseId) && e.caseId === q.caseId && nonempty(e.family)
    && nonempty(q.sourceText) && TYPES.includes(q.sourceType)
    && (b.sourceType === 'mixed' || b.sourceType === q.sourceType)
    && ['station','scenarioGroup'].every(k => q[k] == null || typeof q[k] === 'string')
    && Object.keys(q).every(k => ['caseId','sourceText','sourceType','scenarioGroup','station','segments'].includes(k)),
    '题目 ID、来源或原文无效');
  if (q.segments) {
    unique(q.segments, s => s.id, '片段');
    for (const s of q.segments) {
      ensure(nonempty(s.id) && nonempty(s.text)
        && Object.keys(s).every(k => ['id','text','station','material','equipment','stepId','groupId','timestamp','hand'].includes(k)
          && typeof s[k] === 'string'), '题目片段格式无效');
    }
  }
}

export function checkPrediction(b, q, p) {
  ensure(record(p) && p.caseId === q.caseId && p.sourceText === q.sourceText
    && p.sourceType === q.sourceType && p.ruleVersion === b.ruleVersion && p.ruleHash === b.ruleHash
    && (((!b.settingsHash || b.settingsHash === p.settingsHash)
      && (!b.modelVersion || b.modelVersion === p.modelVersion))
      || (b.resumedFromVersion==='1.7' && nonempty(b.intermediateSettingsHash) && nonempty(b.intermediateModelVersion)
        && p.settingsHash===b.intermediateSettingsHash && p.modelVersion===b.intermediateModelVersion)
      || (['1.7','1.8'].includes(b.resumedFromVersion) && nonempty(b.continuedSettingsHash) && nonempty(b.continuedModelVersion)
        && p.settingsHash===b.continuedSettingsHash && p.modelVersion===b.continuedModelVersion))
    && (p.rows == null ? nonempty(p.error) : arrayOf(p.rows,resultRow))
    && ['trace','semanticActions','segments','runtime'].every(k=>p[k]==null || arrayOf(p[k],record))
    && !['answer','expectedUnits','correctedResult','judgement'].some(k => Object.hasOwn(p,k)),
    '首次预测与原题或规则版本不一致');
}

export function checkTrials(b, q, trials) {
  ensure(b.purpose === 'eval', '只允许独立评估记录对照试验');
  unique(trials, run => run.runId, '对照试验');
  for (const run of trials) {
    ensure(nonempty(run.runId) && Object.keys(run).every(k => ['runId','off','on'].includes(k)), '对照试验格式无效');
    for (const key of ['off','on']) if (run[key]) checkPrediction(b, q, run[key]);
  }
}

export function checkDetails(b, id, {answer:a,judgement:j,learning,evaluations,trials}, pairs=trials) {
  if (a != null) {
    ensure(record(a) && a.caseId === id && a.reviewedByUser === true && nonempty(a.ruleVersion)
      && Array.isArray(a.expectedUnits), '答案 ID、审核确认或规则版本缺失');
    unique(a.expectedUnits, unit => unit.unitId, '答案单元');
    for (const u of a.expectedUnits) {
      ensure(validID(u.unitId) && codeList(u.codes)
        && (!u.acceptableAlternatives || arrayOf(u.acceptableAlternatives,codeList))
        && (!u.events || arrayOf(u.events,record)), '答案单元或代码格式无效');
    }
  }
  if (j != null) {
    const c=j.correctedResult;
    ensure(record(j) && j.caseId === id && GRADES.includes(j.validation) && arrayOf(j.differences,record)
      && record(j.metrics) && record(c) && arrayOf(c.rows,resultRow)
      && codeList(c.referenceCodes) && codeList(c.derivedCodes), '判题记录与题目不匹配');
    if (['verified','reference'].includes(j.validation)) {
      ensure(a && a.ruleVersion === b.ruleVersion, '缺少相容版本的人工审核答案');
    }
  }
  if (learning != null) ensure(b.purpose === 'learn' && record(learning) && j
    && (!learning.items || arrayOf(learning.items,record))
    && (!learning.knowledgeIds || codeList(learning.knowledgeIds)), '缺少可学习的判题记录');
  if (evaluations != null) {
    ensure(b.purpose === 'eval' && Array.isArray(pairs), '评估记录缺少独立对照');
    const runs = new Map(pairs.map(t=>[t.runId,t]));
    for (const [runId,score] of unique(evaluations, s=>s.runId, '对照判题')) {
      const pair = runs.get(runId);
      ensure(pair?.off && pair?.on, '对照判题缺少已冻结的两组结果');
      if (nonempty(score.excluded)) continue;
      ensure(score.off && score.on && !pair.off.enhanced && pair.on.enhanced
        && ['mode','settingsHash','knowledgeVersion','modelVersion','ruleHash'].every(k=>pair.off[k]===pair.on[k]),
        '对照条件不同，不能纳入独立评估');
      for (const side of ['off','on']) checkDetails(b,id,{answer:a,judgement:score[side]});
    }
  }
}

export function trainable(b, e) {
  return b.purpose === 'learn' && !b.deleted && !b.imported && !!e.firstPrediction && !e.firstPrediction.error
    && e.answer?.reviewedByUser === true && e.answer.ruleVersion === b.ruleVersion
    && e.judgement?.validation === 'verified';
}

export const references = item => [...item.sources, ...(item.counterexamples || [])];
export function checkItem(item) {
  ensure(record(item) && nonempty(item.id) && ['L1','L2','L3'].includes(item.level)
    && ['case','lexical','role','state','boundary','rule'].includes(item.kind)
    && ['active','candidate','disabled','quarantine'].includes(item.status)
    && TYPES.includes(item.sourceType) && nonempty(item.ruleVersion) && nonempty(item.ruleHash)
    && Array.isArray(item.sources) && item.sources.length
    && (!item.counterexamples || Array.isArray(item.counterexamples)), '学习知识字段不完整');
  ensure(item.status !== 'active' || (item.kind !== 'rule' && item.level !== 'L3' && !item.counterexamples?.length),
    '存在反例或规则争议的知识不能激活');
  for (const ref of references(item)) {
    ensure(record(ref) && validID(ref.batchId) && validCase(ref.caseId) && nonempty(ref.family), '知识缺少来源');
  }
}

export async function digest(data) {
  const bytes = new TextEncoder().encode(JSON.stringify(data));
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256',bytes));
  return Array.from(hash,x=>x.toString(16).padStart(2,'0')).join('');
}

function checkArchive(a) {
  ensure(record(a) && nonempty(a.id) && natural(a.version) && Array.isArray(a.knowledge)
    && Array.isArray(a.history) && arrayOf(a.versions,record) && arrayOf(a.logs,record), '历史归档格式无效');
}

// A checksum detects damaged transfers. It is not a mark of trust. Even when
// records validate, external knowledge is archived outside the live index.
export async function readBackup(data) {
  ensure(record(data) && data.schema === SCHEMA && KINDS.includes(data.kind) && natural(data.version)
    && natural(data.exportedAt) && record(data.legacy) && Array.isArray(data.legacy.feedback)
    && Array.isArray(data.legacy.examples) && Array.isArray(data.history)
    && arrayOf(data.logs,record) && arrayOf(data.versions,record)
    && Object.keys(data).every(k => ['schema','kind','exportedAt','version','batches','knowledge',
      'versions','history','logs','legacy','archives','checksum'].includes(k)), '学习备份的版本或格式不受支持');
  checkPrivacy(data);
  const {checksum,...payload} = data;
  ensure(nonempty(checksum) && checksum === await digest(payload), '备份校验失败，请使用原始导出文件');
  const batches = unique(data.batches, row=>row.batch?.batchId, '批次');
  const bySource = new Map();
  for (const [id, {batch:b,entries}] of batches) {
    checkBatch(b);
    ensure(data.kind === 'all' || b.purpose === (data.kind === 'evaluation' ? 'eval' : 'learn'), '备份与批次用途不符');
    const cases = unique(entries, e=>e.caseId, '测试题');
    ensure(cases.size === b.count, '备份批次题量不一致');
    const frozen = entries.filter(e=>e.firstPrediction).length;
    ensure((b.frozenCount==null || b.frozenCount===frozen) && (frozen===b.count
      || ['ready','paused','testing'].includes(b.phase)), '首答与批次完成状态不一致');
    for (const e of entries) {
      checkQuestion(b,e);
      if (e.firstPrediction) checkPrediction(b,e.question,e.firstPrediction);
      if (e.trials) checkTrials(b,e.question,e.trials);
      checkDetails(b,e.caseId,e);
      if (e.answer || e.judgement || e.learning || e.trials || e.evaluations) {
        ensure(frozen === b.count, '缺少完整首次预测，拒绝恢复答案');
      }
      ensure(data.kind !== 'training' || trainable(b,e), '训练备份包含未经验证的案例');
    }
    bySource.set(id,cases);
  }
  const current=unique(data.knowledge, k=>k.id, '知识');
  const versions=unique(data.versions, v=>v.version, '知识版本');
  unique(data.archives, a=>a.id, '历史归档');
  for (const archive of data.archives) checkArchive(archive);
  if (data.kind==='all') {
    ensure(versions.size===data.version+1 && [...versions.keys()].every(v=>natural(v) && v<=data.version),
      '知识变更历史缺少版本');
    const latest=new Map();
    for (const k of data.history) {
      ensure(record(k),'知识历史记录无效');
      const previous=latest.get(k.id);
      ensure(natural(k.version) && k.version>(previous?.version||0),'历史知识版本冲突');
      latest.set(k.id,k);
    }
    ensure(current.size===latest.size && [...latest].every(([id,k])=>
      JSON.stringify(k)===JSON.stringify(current.get(id))),'知识快照与变更历史不一致');
  } else {
    ensure(!data.history.length && !data.versions.length && !data.archives.length && !data.logs.length
      && !data.legacy.examples.length && !data.legacy.feedback.length
      && (!current.size || data.kind==='training'), '分组备份混入了其他用途的数据');
  }
  function verifySources(items, archived, version) {
    for (const item of items) {
      checkItem(item);
      ensure(data.kind!=='training' || item.status==='active','训练备份包含未启用的知识');
      ensure(natural(item.version) && item.version <= version, '备份知识版本不一致');
      for (const [i,ref] of references(item).entries()) {
        const b = batches.get(ref.batchId)?.batch;
        const e = bySource.get(ref.batchId)?.get(ref.caseId);
        const type=i<item.sources.length?item.sourceType:ref.sourceType;
        ensure(b && e && !!b.imported===archived && b.purpose === 'learn' && ref.family === e.family
          && b.ruleHash===item.ruleHash && b.ruleVersion===item.ruleVersion
          && (ref.scenarioGroup||'')===(e.question.scenarioGroup||'')
          && type === e.question.sourceType, '备份知识与案例来源不符');
      }
    }
  }
  for (const key of ['knowledge','history']) {
    verifySources(data[key],false,data.version);
    for (const archive of data.archives) verifySources(archive[key],true,archive.version);
  }
  return data;
}
