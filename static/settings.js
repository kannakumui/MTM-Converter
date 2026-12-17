import { $, state, api, icon, openPanel, escape as h, choice, numberField, buttons, pairs,
  weightOptions, distanceOptions, pickOptions, placeOptions, saveBlob, alertUser } from './common.js';

const tabs={model:'模型接口',defaults:'默认参数',rules:'规则库'};
const protocols=[['chat','OpenAI Chat Completions'],['responses','OpenAI Responses'],['ollama','Ollama 原生'],['llama','llama.cpp（本机）']];
const setting=(label,html)=>'<div class="setting-line"><b>'+h(label)+'</b><span>'+html+'</span></div>';

export function openSettings(tab, onSave) {
  const url=state.config.downloadUrl;
  const download=url && /^\/(?![\/\\])/.test(url) ?
    '<a class="link download" href="'+h(url)+'" download>'+icon('import')+'下载源码</a>':'';
  openPanel('设置','<nav class="tabs">'+Object.entries(tabs).map(([key,label])=>
    '<button data-tab="'+key+'" aria-pressed="'+(key===tab)+'">'+label+'</button>').join('')+
    download+'</nav><div id="setting-body"></div>', 'settings');
  document.querySelectorAll('[data-tab]').forEach(btn=>btn.onclick=()=>openSettings(btn.dataset.tab,onSave));

  async function save(key, data) {
    if (state.busy) return;
    $('dialog-error').hidden=true;
    state.busy=true;
    $('dialog-content').inert=true;
    $('close-dialog').disabled=true;
    let config;
    try {
      config=await api(key,data);
    } catch(error) {alertUser(error);}
    finally {
      state.busy=false;
      $('dialog-content').inert=false;
      $('close-dialog').disabled=false;
    }
    if(config) await onSave(config,key);
  }

  if(tab==='model') modelForm(save);
  if(tab==='defaults') defaultsForm(save);
  if(tab==='rules') library(save);
}

function modelForm(save) {
  const m=state.config.model;
  const checked=m.enabled?' checked':'';
  const keyText=m.hasKey?'服务端已配置':(['ollama','llama'].includes(m.protocol)?'本机模型无需密钥':'服务端未配置');
  $('setting-body').innerHTML='<form id="model-form">'+
    '<label class="check"><input id="model-on" type="checkbox"'+checked+'><span>启用 AI 解析</span></label>'+
    '<p class="hint">选择 AI 解析并开始转换时，原文将发送至下方模型服务。本地解析无需调用模型。</p>'+
    '<fieldset class="fields" '+(m.editable?'':'disabled')+'>'+
    choice('protocol','接口协议',protocols,m.protocol)+
    '<label class="field">模型名称<input id="model-name" maxlength="180" value="'+h(m.model)+'" placeholder="填写服务端模型名称" autocomplete="off"></label>'+
    '<label class="field wide">API Base URL<input id="base-url" maxlength="500" type="url" autocomplete="off" value="'+h(m.baseUrl)+'" placeholder="https://example.com/v1"></label></fieldset>'+
    setting('API Key',h(keyText))+
    '<div class="hint">'+(m.editable?'在服务端运行 <code>python configure.py</code> 或设置环境变量 <code>MTM_API_KEY</code>，然后重启服务。请勿将密钥写入地址。':'当前服务的接口由管理员配置。可在此启用或停用模型。')+'</div>'+
    '<div class="test-line"><button class="link" id="check-model" type="button">'+icon('local')+'测试连接</button><span id="test-result" role="status"></span></div>'+
    buttons('保存设置')+'</form>';
  const collect=()=>({enabled:$('model-on').checked,model:$('model-name').value.trim(),
    baseUrl:$('base-url').value.trim(),protocol:$('protocol').value});
  function changed(){
    const modified=Object.entries(collect()).some(([key,v])=>m[key]!==v);
    $('check-model').disabled=modified || !m.configured || !m.enabled;
    $('test-result').textContent=modified?'请先保存设置再测试连接':!m.configured || !m.enabled?'请先配置并启用模型':'测试将发起一次简短的模型请求';
  }
  $('model-form').oninput=changed;
  changed();
  $('check-model').onclick=async()=>{
    const out=$('test-result');
    $('check-model').disabled=true;
    out.textContent='正在测试…';
    try {
      const result=await api('model/check',{});
      out.textContent=result.message;
    } catch(error){out.textContent=error.message;}
    finally {if($('test-result')===out) $('check-model').disabled=Object.entries(collect()).some(([k,v])=>m[k]!==v);}
  };
  $('model-form').onsubmit=event=>{
    event.preventDefault();
    save('model',collect());
  };
}

function defaultsForm(save) {
  const d=state.config.defaults;
  $('setting-body').innerHTML='<form id="defaults-form">'+
    '<p class="hint">仅补足当前动作所需的缺失条件。原文明示和手动填写的值优先。保存后会重新编码当前结果。</p><div class="fields">'+
    choice('d-weight','重量档',weightOptions,d.重量档)+
    choice('d-grip','抓取难度',pickOptions,d.抓取)+
    choice('d-place','放置精度',placeOptions,d.放置)+
    choice('d-distance','距离档',distanceOptions,d.距离档)+
    choice('d-switch','启动操作',['单一','组合'],d.B类型)+
    numberField('d-quantity','数量',d.数量)+numberField('d-frequency','频率',d.频率)+'</div>'+
    '<button type="button" id="reset-values" class="link">填入规则库默认值</button>'+buttons('保存默认值')+'</form>';
  const ids={'重量档':'weight','抓取':'grip','放置':'place','距离档':'distance','B类型':'switch','数量':'quantity','频率':'frequency'};
  $('reset-values').onclick=()=>{
    for(const [key,id] of Object.entries(ids)) $('d-'+id).value=state.config.rules.参数.默认值[key];
  };
  $('defaults-form').onsubmit=event=>{
    event.preventDefault();
    const defaults={};
    for(const [key,id] of Object.entries(ids)){
      const value=$('d-'+id).value;
      defaults[key]=['数量','频率','距离档'].includes(key)?Number(value):value;
    }
    if(defaults.数量<=0 || defaults.频率<=0)return alertUser('数量和频率需大于零。');
    save('defaults',{defaults});
  };
}

const display=value=>Array.isArray(value)?value.join('、'):String(value??'');
function library(save) {
  const r=state.config.rules;
  const tables={
    '编码条件':[['基础码','类别','条件','后缀'],r.编码.条件表.map(x=>[x.基础码,x.类别,pairs(x.条件),x.需距离后缀?'距离档':'—'])],
    '动作分类':[['类别','名称','进入条件','句型','距离依据'],Object.entries(r.句型).map(([k,x])=>[k,x.名称,x.进入条件,x.句型,x.距离依据])],
    '拆分与合并':[['编号','条件','处理','依据'],r.拆分与例外.map(x=>[x.id,x.当,x.处理,x.依据])],
    '专业词汇':[['编号','词条','同义候选','角色提示'],r.词汇.词条.map(x=>[x.id,x.词,x.同义候选,x.角色提示])],
    '补充词汇':[['分组','词条'],Object.entries(r.词汇.补充词)],
    '来源与版本':[['标记','说明'],[['名称',r.名称],['版本',r.版本],['范围',r.适用范围],['默认值',pairs(r.参数.默认值)],...Object.entries(r.来源)]]
  };
  $('setting-body').innerHTML='<div class="rule-title"><strong>'+h(r.名称)+' v'+h(r.版本)+'</strong>'+
    '<button class="link" id="download-rules">'+icon('export')+'导出</button>'+
    '<button class="link" id="upload-rules">'+icon('import')+'导入更新</button></div>'+
    '<div class="rule-controls">'+choice('section','规则分类',Object.keys(tables),'编码条件')+
    '<label class="field">搜索当前分类<input type="search" id="filter" placeholder="输入关键词或编号"></label></div>'+
    '<div class="library"><table><thead id="lib-head"></thead><tbody id="lib-rows"></tbody></table></div>'+
    '<footer class="actions"><button id="reset-rules">恢复内置规则库</button><button data-close class="primary">完成</button></footer>';
  function show() {
    const [heads,rows]=tables[$('section').value];
    const q=$('filter').value.trim().toLowerCase();
    $('lib-head').innerHTML='<tr>'+heads.map(v=>'<th>'+h(v)+'</th>').join('')+'</tr>';
    $('lib-rows').innerHTML=rows.filter(row=>row.map(display).join(' ').toLowerCase().includes(q))
      .map(row=>'<tr>'+row.map(cell=>'<td>'+h(display(cell))+'</td>').join('')+'</tr>').join('') ||
        '<tr><td colspan="'+heads.length+'">没有匹配的规则</td></tr>';
    document.querySelector('.library').scrollTop=0;
  }
  $('section').onchange=()=>{$('filter').value='';show();};
  $('filter').oninput=show;
  show();
  $('download-rules').onclick=()=>saveBlob(new Blob([JSON.stringify(r,null,2)],{type:'application/json'}),'mtm-uas-v'+r.版本+'.json');
  $('upload-rules').onclick=()=>$('rules-file').click();
  $('rules-file').onchange=async event=>{
    const file=event.target.files[0];
    event.target.value='';
    if(!file) return;
    try {
      const rules=JSON.parse(await file.text());
      if(!rules || typeof rules!=='object' || Array.isArray(rules)) return alertUser('需要完整的规则库 JSON 对象。');
      if(confirm('使用 '+file.name+' 替换当前规则库？此操作将重置默认参数并重新编码。可先导出当前版本备份。')) save('rules',{rules});
    } catch {alertUser('无法读取规则库，请检查文件和 JSON 格式。');}
  };
  $('reset-rules').onclick=()=>{
    if(confirm('恢复内置规则库并重新编码？当前导入的版本将被替换，默认参数也会重置。')) save('rules',{rules:null});
  };
}
