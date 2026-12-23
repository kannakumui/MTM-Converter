import { $, escape as h, options, weightOptions, distanceOptions, pickOptions, placeOptions } from './common.js';

const choices={
  重量kg:null,重量档:weightOptions,距离cm:null,距离档:distanceOptions,抓取:pickOptions,
  放置:placeOptions,B类型:['单一','组合'],数量:null,频率:null
};
const fieldNames={重量kg:'重量（kg）',距离cm:'距离（cm）',B类型:'启动操作'};
export function profileEditor(profiles){
  const host=$('profile-list');
  function add(entry={scope:'工站',name:'',field:'距离cm'}){
    const line=document.createElement('div');
    line.className='profile';
    line.innerHTML=`
      <select aria-label="匹配范围">${options(['工站','物料','设备'],entry.scope)}</select>
      <input type="text" aria-label="完整名称" placeholder="输入完整名称" required maxlength="200" value="${h(entry.name)}">
      <select aria-label="已确认字段">${options(Object.keys(choices).map(k=>[k,fieldNames[k]||k]),entry.field)}</select>
      <div class="profile-value"></div><button class="link" type="button">删除</button>`;
    const field=line.children[2];
    const value=line.children[3];
    function refresh(v){
      const opts=choices[field.value];
      value.innerHTML=opts ? '<select required aria-label="已确认值">'+options([['','请选择'],...opts],v)+'</select>':
        '<input type="number" step="any" min="0" aria-label="已确认值" placeholder="数值" required value="'+h(v)+'">';
    }
    field.onchange=()=>refresh('');
    line.querySelector('button').onclick=()=>line.remove();
    refresh(entry.value);
    host.append(line);
    return line;
  }
  profiles.forEach(add);
  $('profile-add').onclick=()=>add().children[1].focus();
  return ()=>Array.from(host.children,line=>{
    const [scope,name,field,holder]=line.children;
    const control=holder.firstElementChild;
    const value=control.type==='number'||field.value==='距离档'?Number(control.value):control.value;
    return {scope:scope.value,name:name.value.trim(),field:field.value,value};
  });
}
