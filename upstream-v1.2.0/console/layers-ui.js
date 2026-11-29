(() => {
  'use strict';
  const editor=document.getElementById('personaBody');if(!editor)return;
  const box=document.createElement('details');box.className='card';box.style.marginTop='16px';box.innerHTML=`<summary>分层人设与表达</summary><p class="note">当前选中人设。首次保存保留原文备份；分层与原文只使用一种。原文“保存”会切回单文件。</p>
  <div class="row"><button class="btn sm" id="layerRead">读取当前人设</button><button class="btn sm" id="layerAdd" disabled>增加段落</button></div><p class="note" id="layerStatus"></p><div id="layerList"></div>
  <div class="row" style="margin:14px 0"><label><input id="layerDedupe" type="checkbox">去除句内重复</label><label><input id="layerTone" type="checkbox">自然表达</label><label><input id="layerLoops" type="checkbox">待办接话</label><label><input id="layerProactive" type="checkbox">补充话题</label></div>
  <div class="api-fields"><label>角色音色（可留空）<input id="layerVoice" type="text" placeholder="跟随默认"></label><label>语速（可留空）<input id="layerRate" type="text" placeholder="-10%"></label><label>音高（可留空）<input id="layerPitch" type="text" placeholder="+4Hz"></label></div>
  <div class="row" style="margin-top:14px"><button class="btn primary" id="layerSave" disabled>保存分层</button><button class="btn" id="layerLegacy" disabled>使用原单文件</button></div>`;
  editor.parentElement.append(box);const el=id=>document.getElementById(id);let selected='',rows=[];
  function render(){
    el('layerList').replaceChildren();rows.forEach((r,i)=>{
      const row=document.createElement('div');row.style.marginTop='12px';
      const header=document.createElement('div');header.className='row';const name=document.createElement('input');name.type='text';name.value=r.name;name.maxLength=40;name.oninput=()=>r.name=name.value;name.style.flex='1';header.append(name);
      for(const [label,offset] of [['上移',-1],['下移',1],['移除',0]]){
        const b=document.createElement('button');b.className='btn sm';b.textContent=label;b.disabled=offset===0?rows.length<=1:i+offset<0||i+offset>=rows.length;
        b.onclick=()=>{if(offset)[rows[i],rows[i+offset]]=[rows[i+offset],rows[i]];else rows.splice(i,1);render();};header.append(b);
      }
      const text=document.createElement('textarea');text.value=r.text;text.style.minHeight='140px';text.oninput=()=>r.text=text.value;row.append(header,text);el('layerList').append(row);
    });
  }
  async function load(){
    selected='';el('layerSave').disabled=el('layerLegacy').disabled=el('layerAdd').disabled=true;
    const persona=state.activePersona;if(!persona){el('layerStatus').textContent='先选择并保存一个人设。';return;}
    try{
      const r=await post('/api/persona-layers/load',{persona});if(state.activePersona!==persona)return;
      selected=persona;rows=r.layers;render();const o=r.overrides;
      for(const [id,key] of [['layerDedupe','dedupe'],['layerTone','toneEnabled'],['layerLoops','openLoops'],['layerProactive','proactiveExpression']])el(id).checked=!!o[key];
      for(const [id,key] of [['layerVoice','voice'],['layerRate','rate'],['layerPitch','pitch']])el(id).value=o[key]||'';
      el('layerStatus').textContent=persona+' · '+(r.layered?'分层生效':'原始人设');el('layerSave').disabled=el('layerLegacy').disabled=el('layerAdd').disabled=false;
    }catch(e){el('layerStatus').textContent=e.message;}
  }
  el('layerRead').onclick=()=>load();box.ontoggle=()=>{if(box.open)load();};
  el('layerAdd').onclick=()=>{if(rows.length>=16)return toast('最多16个段落',true);rows.push({name:'补充设定',text:''});render();};
  el('layerSave').onclick=async()=>{
    if(selected!==state.activePersona)return toast('人设已切换，请重新读取',true);
    const overrides={dedupe:el('layerDedupe').checked,toneEnabled:el('layerTone').checked,openLoops:el('layerLoops').checked,proactiveExpression:el('layerProactive').checked};
    for(const [id,key] of [['layerVoice','voice'],['layerRate','rate'],['layerPitch','pitch']])if(el(id).value.trim())overrides[key]=el(id).value.trim();
    el('layerSave').disabled=true;
    try{await post('/api/persona-layers/save',{persona:selected,layers:rows,overrides});toast('分层已保存，后续回复生效');await load();}catch(e){toast(e.message,true);el('layerSave').disabled=false;}
  };
  el('layerLegacy').onclick=async()=>{if(selected!==state.activePersona)return toast('请重新读取当前人设',true);try{await post('/api/persona-layers/legacy',{persona:selected});toast('已使用原单文件');await load();}catch(e){toast(e.message,true);}};
})();
