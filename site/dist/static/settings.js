import {profileEditor} from './profiles.js';
import { $, state, api, icon, openPanel, escape as h, choice, numberField, buttons, pairs,
  weightOptions, distanceOptions, pickOptions, placeOptions, saveBlob, alertUser } from './common.js';


const tabs={defaults:'默认参数',embedded:'本地 AI',model:'外部 AI',rules:'规则库',cases:'审核案例'};
const protocols=[['chat','OpenAI Chat Completions'],['responses','OpenAI Responses'],['ollama','Ollama 原生'],['llama','llama.cpp']];
const setting=(label,html)=>'<div class="setting-line"><b>'+h(label)+'</b><span>'+html+'</span></div>';

export function openSettings(tab, onSave) {
  openPanel('设置','<nav class="tabs" aria-label="设置分类">'+Object.entries(tabs).map(([key,label])=>
    '<button data-tab="'+key+'" aria-pressed="'+(key===tab)+'">'+label+'</button>').join('')+
    '</nav><p role="status" id="settings-note"></p><div id="setting-body"></div>', 'settings');
  $('panel').querySelectorAll('[data-tab]').forEach(btn=>btn.onclick=()=>{
    if(btn.dataset.tab===tab)return;
    openSettings(btn.dataset.tab,onSave);
    $('panel').querySelector('[data-tab][aria-pressed=true]')?.focus({preventScroll:true});
  });

  async function save(key, data) {
    if (state.busy) return;
    $('dialog-error').hidden=true;
    state.busy=true;
    $('dialog-content').inert=true;
    $('close-dialog').disabled=true;
    const note=$('settings-note');
    const primary=$('setting-body').querySelector('button[type=submit].primary');
    const label=primary?.textContent;
    note.textContent=key==='cases/delete'?'正在删除案例…':'正在保存设置…';
    if(primary)primary.textContent='正在保存…';
    let config;
    try {
      config=await api(key,data);
    } catch(error) {alertUser(error);}
    finally {
      state.busy=false;
      $('dialog-content').inert=false;
      $('close-dialog').disabled=false;
      note.textContent='';
      if(primary)primary.textContent=label;
    }
    if(config) await onSave(config,key);
  }

  if(tab==='embedded') $('setting-body').innerHTML='<h3>本地 AI · 已冻结</h3><p>保留 Qwen3-4B 与原有缓存。V2.3 仅使用本机词库、内置参考、工序规则和个人纠正。</p>';
  if(tab==='model') $('setting-body').innerHTML='<h3>外部接口 · 已停用</h3><p>原配置已保留，转换不会发送原文。</p>'+setting('接口协议',state.config.model.protocol)+setting('模型',state.config.model.model||'未配置');
  if(tab==='defaults') defaultsForm(save);
  if(tab==='rules') library(save);
  if(tab==='cases') showExamples(save);
}

async function showExamples(save){
  const root=$('setting-body');
  root.innerHTML='<p role="status" class="hint">正在读取审核案例…</p>';
  try {
    const entries=await api('cases',{});
    if(root!==$('setting-body'))return;
    root.innerHTML='<div class="trace case-library"><p class="hint">'+(entries.length?
      '本机已保存 '+entries.length+' 条。外部 AI 引用案例前需单独授权。已核实参数仅供查阅，更换规则库会清空旧案例。':
      '暂无审核案例。确认转换结果时，可将已核实的动作保存为案例。')+'</p>'+
      entries.map((x,i)=>`<details><summary>${h(x.station||x.scope)} · ${h(x.family)} · ${h(x.standard)}</summary>
      <p>${h(x.source)}</p><p>拆合依据　${h(x.boundaries)}</p>
      <p>适用条件　${h([x.scope,x.station,x.material,x.equipment,...x.rules].filter(Boolean).join(' · '))}</p>
      <p>核实参数　${h(pairs(x.parameters))}</p><p>排除依据　${h(x.rejected||'未填写')}</p>
      <button type="button" class="link" data-remove-case="${i}">删除案例</button></details>`).join('')+'</div>';
    for(const b of root.querySelectorAll('[data-remove-case]')) b.onclick=()=>{
      if(confirm('从此浏览器删除这条参考案例？'))save('cases/delete',{position:Number(b.dataset.removeCase)});
    };
  }catch(err){
    if(root===$('setting-body')&&$('panel').open){root.replaceChildren();alertUser(err);}
  }
}

function modelForm(save) {
  const m=state.config.model;
  const checked=m.enabled?' checked':'';

  $('setting-body').innerHTML='<form id="model-form">'+
    '<label class="check"><input id="model-on" type="checkbox"'+checked+'><span>启用外部 AI 接口</span></label>'+
    '<p class="hint transfer-note">外部 AI 会向所选服务发送工序原文、词义和判断条件。勾选案例参考后，相关案例原文、标准句、类别和审核依据也会发送。快速转换和本地 AI 均在本机处理。</p>'+
    '<fieldset class="fields" '+(m.editable?'':'disabled')+'>'+
    choice('protocol','接口协议',protocols,m.protocol)+
    '<label class="field">模型名称<input id="model-name" maxlength="180" value="'+h(m.model)+'" placeholder="填写服务端模型名称" autocomplete="off"></label>'+
    '<label class="field wide">接口地址（API Base URL）<input id="base-url" maxlength="500" type="url" autocomplete="off" value="'+h(m.baseUrl)+'" placeholder="https://example.com/v1"></label></fieldset>'+
    '<label class="field wide">API Key（可选，仅当前标签页有效）<input type="password" autocomplete="new-password" maxlength="4096" id="session-key" placeholder="'+(m.hasKey?'已设置，留空可保留':'仅在接口要求时输入')+'"></label>'+
    (m.hasKey?'<label class="check"><input type="checkbox" id="remove-key"><span>清除当前密钥</span></label>':'')+
    '<p class="hint">密钥仅存于内存，刷新或更换接口后需重新输入。请勿将密钥写入地址。</p>'+
    '<div class="test-line" id="models-box"><button class="link" id="list-models" type="button">获取模型列表</button><span id="list-result" role="status">只查询模型名称，不发送工序内容</span></div>'+
    '<select id="listed-models" aria-label="从接口返回的模型中选择" hidden></select>'+
    '<div class="test-line"><button class="link" id="check-model" type="button">'+icon('local')+'测试连接</button><span id="test-result" role="status"></span></div>'+
    '<details class="connection-options"><summary>分析结构与连接要求</summary>'+
    '<fieldset '+(m.editable?'':'disabled')+'>'+
    choice('analysis-profile','语义分析结构',[['auto','自动选择'],['full','完整 · 能力较强的模型'],['compact','精简 · 小模型和短上下文']],m.analysisProfile||'auto')+
    '</fieldset><p class="hint">普通窗口请求一次，遇到证据或语义冲突时可追加一次局部复核。浏览器直连接口，服务需允许本站跨域请求（CORS）。</p></details>'+
    buttons('保存设置')+'</form>';
  const collect=()=>({analysisProfile:$('analysis-profile').value,enabled:$('model-on').checked,model:$('model-name').value.trim(),
    baseUrl:$('base-url').value.trim(),protocol:$('protocol').value});
  const list=$('list-models'), select=$('listed-models'), note=$('list-result');
  let revision=0,testing=false;
  const modified=()=>!!$('session-key').value || !!$('remove-key')?.checked ||
    Object.entries(collect()).some(([key,v])=>(m[key]??(key==='analysisProfile'?'auto':''))!==v);
  function changed(event){
    $('models-box').hidden=!['chat','responses'].includes($('protocol').value);
    if(['base-url','protocol','session-key','remove-key'].includes(event?.target?.id)){
      revision++;
      select.hidden=true;
      select.replaceChildren();
      note.textContent='只查询模型名称，不发送工序内容';
    }
    const dirty=modified();
    $('check-model').disabled=testing || dirty || !m.configured || !m.enabled;
    $('test-result').removeAttribute('data-ok');
    $('test-result').textContent=dirty?'先保存设置，再测试连接':!m.configured || !m.enabled?'先配置并启用外部 AI':testing?'正在测试…':'只检查连接和原文定位，无法验证分类准确性';
  }
  list.onclick=async()=>{
    const rev=revision;
    list.disabled=true;
    select.hidden=true;
    note.textContent='正在查询…';
    try{
      const {models}=await api('model/list',{protocol:$('protocol').value,baseUrl:$('base-url').value.trim(),
        sessionKey:$('session-key').value,clearKey:!!$('remove-key')?.checked});
      if(rev!==revision || $('list-models')!==list) return;
      const current=$('model-name').value.trim();
      const has=models.includes(current);
      const sorted=models.sort((a,b)=>Number(b.startsWith('gpt-'))-Number(a.startsWith('gpt-')));
      select.replaceChildren(new Option('选择模型并填入名称',''),...sorted.map(id=>new Option(id,id)));
      if(has) select.value=current;
      select.hidden=false;
      note.textContent=(current?(has?'当前模型在列表中。':'列表中没有当前名称。'):'')+'共 '+models.length+' 个，需支持结构化输出。';
    }catch(error){if(rev===revision)note.textContent=error.message;}
    finally{list.disabled=false;}
  };
  select.onchange=()=>{
    if(!select.value)return;
    $('model-name').value=select.value;
    note.textContent='已填入模型名称，请保存设置后测试连接。';
    changed();
  };
  $('model-form').oninput=changed;
  changed();
  $('check-model').onclick=async()=>{
    const out=$('test-result');
    testing=true;
    $('check-model').disabled=true;
    out.removeAttribute('data-ok');
    out.textContent='正在测试…';
    let ok=false,message;
    try {
      const result=await api('model/check',{});
      message=result.message;
      ok=true;
    } catch(error){message=error.message;}
    testing=false;
    // Only a check of the saved endpoint may update its status in the workspace.
    // An unsaved draft, replaced profile or stale dialog may not inherit it.
    if(state.config.model!==m)return;
    window.dispatchEvent(new CustomEvent('mtm-connection',{detail:{ok}}));
    if($('test-result')!==out)return;
    changed();
    if(!modified()){
      out.textContent=message;
      out.dataset.ok=String(ok);
    }
  };
  $('model-form').onsubmit=event=>{
    event.preventDefault();
    save('model',{...collect(),sessionKey:$('session-key').value,clearKey:!!$('remove-key')?.checked});
  };
}

function defaultsForm(save) {
  const d=state.config.defaults;
  $('setting-body').innerHTML='<form id="defaults-form">'+
    '<p class="hint">仅在人工修改、原文和已确认参数均未提供有效值时补入默认值。保存后按规则重算，不调用 AI。</p><div class="fields">'+
    choice('d-weight','重量档',weightOptions,d.重量档)+
    choice('d-grip','抓取难度',pickOptions,d.抓取)+
    choice('d-place','放置精度',placeOptions,d.放置)+
    choice('d-distance','距离档',distanceOptions,d.距离档)+
    choice('d-switch','启动操作',['单一','组合'],d.B类型)+
    numberField('d-quantity','数量',d.数量)+numberField('d-frequency','频率',d.频率)+choice('d-fallback','无明确依据时的推测代码',state.config.rules.编码.允许清单,state.config.fallback)+'</div>'+
    '<button type="button" id="reset-values" class="link">填入规则库默认值</button>'+
    '<section class="profiles"><div><h3>已确认参数</h3><button id="profile-add" class="link" type="button">添加条件</button></div>'+
    '<p class="hint">仅填写已核实的值。工站按名称、物料按操作对象、设备按工具或位置等完整名称匹配，也可匹配 JSON 的 material 和 equipment。条件冲突时需人工指定。推测和默认值仅用于候选。</p>'+
    '<div id="profile-list"></div></section>'+buttons('保存参数并重算')+'</form>';
  const getProfiles=profileEditor(state.config.profiles||[]);
  const ids={'重量档':'weight','抓取':'grip','放置':'place','距离档':'distance','B类型':'switch','数量':'quantity','频率':'frequency'};
  $('reset-values').onclick=()=>{
    for(const [key,id] of Object.entries(ids)) $('d-'+id).value=state.config.rules.参数.默认值[key];
    $('settings-note').textContent='已填入规则库默认值，保存后生效。';
  };
  $('defaults-form').onsubmit=event=>{
    event.preventDefault();
    const defaults={};
    for(const [key,id] of Object.entries(ids)){
      const value=$('d-'+id).value;
      defaults[key]=['数量','频率','距离档'].includes(key)?Number(value):value;
    }
    if(defaults.数量<=0 || defaults.频率<=0)return alertUser('数量和频率需大于零。');
    save('defaults',{defaults,profiles:getProfiles(),fallback:$('d-fallback').value});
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
  const note=$('settings-note');
  $('download-rules').onclick=()=>{
    saveBlob(new Blob([JSON.stringify(r,null,2)],{type:'application/json'}),'mtm-uas-v'+r.版本+'.json');
    note.textContent='已请求浏览器下载当前规则库。';
  };
  $('upload-rules').onclick=()=>$('rules-file').click();
  $('rules-file').onchange=async event=>{
    const file=event.target.files[0];
    event.target.value='';
    if(!file) return;
    note.textContent='正在读取规则库…';
    $('dialog-error').hidden=true;
    try {
      const rules=JSON.parse(await file.text());
      if(note!==$('settings-note')||!$('panel').open)return;
      note.textContent='';
      if(!rules || typeof rules!=='object' || Array.isArray(rules)) return alertUser('需要完整的规则库 JSON 对象。');
      if(confirm('使用 '+file.name+' 替换当前规则库？此操作将重置默认参数、清空旧审核案例并重新编码。可先导出当前规则库备份。')) save('rules',{rules});
    } catch {
      if(note!==$('settings-note')||!$('panel').open)return;
      note.textContent='';
      alertUser('无法读取规则库，请检查文件和 JSON 格式。');
    }
  };
  $('reset-rules').onclick=()=>{
    if(confirm('恢复内置规则库并重新编码？当前导入的版本将被替换，默认参数将重置，旧审核案例会清空。')) save('rules',{rules:null});
  };
}
