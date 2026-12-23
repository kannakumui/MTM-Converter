import {$,api,escape as h,openPanel,closePanel} from './common.js';
import {sourceKind,protectSource} from './bank/hint.js';

let explicit='', imported='', boundaries={}, replaced=false;
export function capture(){
  const format=$('format').value;
  return {station:$('station').value,text:$('source').value,format,inputMode:$('input-mode').value,
    ...(explicit?{explicit:true}:{}),inputPath:imported||format,cuts:boundaries};
}
export function wireInput(data){
  // The selector's intent is a local UI detail and never part of a model request.
  const {explicit:ignored,...request}=data;
  return request;
}
export function changed(last){
  if(!last)return false;
  const now=capture();
  return ['station','text','format','inputMode'].some(k=>now[k]!==last[k]) ||
    JSON.stringify(now.cuts)!==JSON.stringify(last.cuts||{});
}
export function setCuts(cuts){boundaries=cuts}
export function markReplacement(){
  const el=$('source');
  replaced=el.value.length>0 && el.selectionEnd-el.selectionStart===el.value.length;
}
export function adapt(id=''){
  const text=$('source').value, field=$('format');
  if(id==='format'){
    explicit=field.value;
    imported='';boundaries={};
    return;
  }
  if(id==='source'){
    imported='';boundaries={};
    if(replaced || !text.trim())explicit='';
    replaced=false;
  }
  const kind=sourceKind(text);
  if(!text.trim()&&!explicit){field.value='text';return}
  if(explicit){field.value=explicit;return}
  field.value=['bank','json','table'].includes(kind)?kind:'text';
}
export function restoreFormat(data){
  explicit=data.explicit?data.format:'';
  imported=data.inputPath==='table'&&data.format==='text'?'table':'';
  boundaries=data.cuts||{};
  replaced=false;
  if(data.format==='json'&&sourceKind(data.text)==='json'&&data.explicit)explicit='json';
  adapt();
}
export function inspectSource(data){
  const type=protectSource(data.text);
  if(data.format==='text'&&type==='bank')return 'bank';
  if(data.format==='text'&&type==='json')return 'json';
  return data.format;
}

function chooseColumn({choices,hasHeader}){
  return new Promise(resolve=>{
    openPanel('选择动作描述列','<form id="column-picker"><label>原文列<select required id="raw-column">'+
      choices.map(c=>'<option value="'+c.index+'">'+h(['第 '+(c.index+1)+' 列',c.label,c.example].filter(Boolean).join(' · '))+'</option>').join('')+
      '</select></label><label class="check"><input type="checkbox" id="has-header" '+(hasHeader?'checked':'')+'>首行是表头</label>'+
      '<footer class="actions"><button type="button" data-close>取消</button><button type="submit" class="primary">使用此列</button></footer></form>','column-panel');
    $('panel').addEventListener('close',()=>resolve(null),{once:true});
    $('column-picker').onsubmit=event=>{
      event.preventDefault();
      resolve({column:Number($('raw-column').value),hasHeader:$('has-header').checked});
      closePanel();
    };
  });
}
export async function readOrdinary(body,busy){
  const table=await api('bank/ordinary',body);
  if(!table.choices)return table;
  busy(false);
  const selection=await chooseColumn(table);
  if(!selection)return null;
  busy(true);
  return api('bank/ordinary',{...body,...selection});
}
