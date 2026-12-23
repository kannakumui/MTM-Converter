export const $ = id => document.getElementById(id);
export const escape = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
}[ch]));
export const copy = value => structuredClone(value);
export const state = {
  config:null, segments:[], excluded:[], rows:[], selected:0, mode:'local', lastInput:null,
  analysis:null, warnings:[], edited:false, busy:false, example:false, resultMode:'', version:''
};

const paths = {
  document:'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h4',
  history:'M3 4v5h5M3 9a9 9 0 1 1 .5 7M12 7v5l3 2',
  academy:'M2 9l10-5 10 5-10 5L2 9Zm4 2v6q6 5 12 0v-6m4-2v7',
  fold:'M3 4h18v16H3zM9 4v16m7-11-3 3 3 3',
  paste:'M8 5H4v16h16V5h-4M8 3h8v5H8zM8 12h8m-8 4h5',
  copy:'M8 8h12v13H8zM4 16V3h12',
  upload:'M3 16v5h18v-5M12 15V3M6 9l6-6 6 6',
  bolt:'M14 2 4 14h7l-1 8 10-12h-7z',
  chip:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
  cloud:'M6 18a4.5 4.5 0 0 1-.4-9 6.4 6.4 0 0 1 12.4 1A4 4 0 0 1 18 18H6z',
  sliders:'M3 7h3m5 0h10M3 17h10m5 0h3M6 5h5v4H6zM13 15h5v4h-5z',
  backup:'M4 12a8 8 0 0 1 14-5l2 2m0-5v5h-5m5 3a8 8 0 0 1-14 5l-2-2m0 5v-5h5',
  import:'M12 3v12m-5-5 5 5 5-5M4 14v6h16v-6',
  export:'M12 16V3m-5 5 5-5 5 5M4 14v6h16v-6',
  settings:'M10 3h4l.6 2.5 2 .9 2.2-1.2 2 3.5-2 1.4v3.8l2 1.4-2 3.5-2.2-1.2-2 .9L14 21h-4l-.6-2.5-2-.9-2.2 1.2-2-3.5 2-1.4v-3.8l-2-1.4 2-3.5 2.2 1.2 2-.9L10 3ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z',
  table:'M3 4h18v16H3zM3 9h18M3 14h18M9 9v11m6-11v11',
  text:'M6 3h8l4 4v14H6zM13 3v5h5M9 12h6m-6 4h6',
  convert:'M3 7h17m-4-4 4 4-4 4M21 17H4m4-4-4 4 4 4',
  down:'m6 9 6 6 6-6',
  attach:'m15 6-8 8a3 3 0 0 0 4 4l9-9a5 5 0 0 0-7-7L3 12a7 7 0 0 0 10 10l8-8',
  clear:'m4 15 9-11 7 6-8 10H9l-5-5ZM8 10l7 6m-4 4h10',
  local:'M3 4h18v12H3zM12 16v4m-5 0h10M6 8l2 2-2 2m5 0h4',
  ai:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
  dot:'M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
  example:'M8 4H4v16h16V4h-4M8 3h8v4H8zM8 11h8m-8 4h6',
  plus:'M12 4v16M4 12h16',
  split:'M4 12h4c5 0 5-6 10-6h2m-3-3 3 3-3 3M8 12c5 0 5 6 10 6h2m-3-3 3 3-3 3',
  merge:'M3 5h3c5 0 5 7 10 7h5m-4-4 4 4-4 4M3 19h3c5 0 5-7 10-7',
  delete:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15m-8 4v7m4-7v7',
  refresh:'M3 10a9 9 0 0 1 15-5l3 3m0-6v6h-6m6 6a9 9 0 0 1-15 5l-3-3m0 6v-6h6',
  edit:'m4 16 12-12 4 4L8 20H4zM14 6l4 4',
  book:'M12 6C9 4 6 4 2 5v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-4-1-7-1-10 1Zm0 0v14',
  close:'M6 6l12 12M18 6 6 18',
  json:'M9 3H8c-3 0-2 4-2 6s-2 3-3 3c1 0 3 1 3 3s-1 6 2 6h1m6-18h1c3 0 2 4 2 6s2 3 3 3c-1 0-3 1-3 3s1 6-2 6h-1',
  audit:'M9 5H4v16h16v-9M9 12l3 3L22 4',
  left:'m14 6-6 6 6 6',right:'m10 6 6 6-6 6',
  save:'m4 12 5 5L20 6',
  warning:'M12 3 2 20h20L12 3Zm0 6v5m0 3v.1',
  info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 11v5m0-9v.1'
};

export const icon = name => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
export function mountIcons() {
  document.querySelectorAll('[data-icon]').forEach(el => {
    el.insertAdjacentHTML('afterbegin', icon(el.dataset.icon));
  });
}
export const options = (values, current) => values.map(v => {
  const [value, label] = Array.isArray(v) ? v : [v, v];
  return `<option value="${escape(value)}"${String(value) === String(current) ? ' selected' : ''}>${escape(label)}</option>`;
}).join('');

export function families(value, long = false) {
  const items = Object.entries(state.config.rules.句型).map(([key, entry]) =>
    [key, long ? key + ' · ' + entry.名称 : key]);
  return options([['', long ? '待判定' : '—'], ...items], value);
}

export function lineStatus(row) {
  const label=row.reviewLevel;
  const css=({'已确认':'ok','待确认－默认参数':'assumed','待确认－语义假设':'inferred','多候选待选':'manual','条件候选':'manual','已阻断':'review','过程单列':'process'})[label]||'manual';
  return '<span title="'+escape([row.reviewStatus,row.reviewReason].filter(Boolean).join(' · '))+'" class="status '+css+'">'+escape(label)+'</span>';
}

export const pairs = object => Object.entries(object ?? {}).map(([key, value]) =>
  key + ' ' + (value === true ? '是' : value === false ? '否' : value)).join(' · ');

export {api} from './worker-api.js';

let toastTimer;
export function toast(message) {
  $('toast').textContent = message;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 2800);
}

export function alertUser(error) {
  const inDialog = $('panel').open;
  const id = inDialog ? 'dialog-error' : 'notice-content';
  $(id).textContent = error?.message ?? String(error);
  if(!inDialog&&$('to-learning'))$('to-learning').hidden=!/答案或审核列|学习中心提交|题目表结构不完整|自动学习/.test($(id).textContent);
  $(inDialog ? 'dialog-error' : 'notice').hidden = false;
}

export function openPanel(title, html, kind = '') {
  $('dialog-title').textContent = title;
  $('dialog-content').innerHTML = html;
  $('panel').className = kind;
  $('dialog-error').hidden = true;
  if (!$('panel').open) $('panel').showModal();
  $('dialog-content').scrollTop = 0;
}

export function closePanel() {
  $('panel').close();
}
export const buttons = label => `<footer class="actions"><button type="button" data-close>取消</button><button type="submit" class="primary">${escape(label)}</button></footer>`;

export function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 45000);
}

export const weightOptions = [['轻','轻 · ≤ 1 kg'],['中','中 · > 1 至 8 kg'],['重','重 · > 8 至 22 kg']];
export const distanceOptions = [[1,'1 · ≤ 20 cm'],[2,'2 · > 20 至 50 cm'],[3,'3 · > 50 至 80 cm']];
export const pickOptions = ['容易','困难','满手'];
export const placeOptions = ['大约','松弛','紧密'];

export function choice(id, label, choices, value, fallback) {
  const list = fallback === undefined ? choices : [['',fallback],...choices];
  return `<label class="field">${escape(label)}<select id="${id}">${options(list, value)}</select></label>`;
}

export function numberField(id, label, value, placeholder = '', lower = '0') {
  return `<label class="field">${escape(label)}<input id="${id}" type="number" min="${lower}" step="any" inputmode="decimal" value="${escape(value)}" placeholder="${escape(placeholder)}"></label>`;
}

