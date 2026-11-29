(() => {
  'use strict';
  const el=id=>document.getElementById(id);
  const card=(parent,id,html)=>{const nested=parent==='qqParameters',box=document.createElement(nested?'section':'div');box.id=id;box.tabIndex=-1;box.className=nested?'parameter-section':'card';if(!nested)box.style.marginTop='16px';box.innerHTML=html;el(parent).appendChild(box);return box;};
  card('tab-api','modelDrawing',`<h2>绘图接口</h2><p class="note">独立接口，仅发送画面描述；密钥留空保留。</p>
  <div class="api-fields"><label>接口类型<select id="drawProvider"><option value="openai">OpenAI 兼容</option><option value="siliconflow">SiliconFlow</option></select></label>
  <label>接口基础地址<input id="drawBase" type="text" placeholder="https://api.example.com/v1"></label>
  <label>模型<input id="drawModel" type="text"></label><label>独立 API Key<input id="drawKey" type="password" autocomplete="new-password" placeholder="未配置"></label>
  <label>尺寸（像素）<select id="drawSize">${['512x512','768x768','1024x1024','1024x1536','1536x1024','auto'].map(v=>`<option>${v}</option>`).join('')}</select></label>
  <label>每小时调用上限<span class="number-with-unit"><input id="drawHour" type="number" min="1" max="30"><span class="number-unit">次</span></span></label><label>每天调用上限<span class="number-with-unit"><input id="drawDay" type="number" min="1" max="200"><span class="number-unit">次</span></span></label></div>
  <p><label><input id="drawEnabled" type="checkbox">启用绘图（微信与 QQ）</label></p><button class="btn primary" id="drawSave" disabled>保存绘图配置</button>`);
  card('qqParameters','qqVoiceParameters',`<h3>语音</h3><p class="note">朗读文本发送给微软 edge-tts；语音在本机识别。微信不支持原生语音回发。</p>
  <div class="qq-voice-grid"><div class="parameter-subgroup"><h4>语音回复</h4><label><input id="voiceEnabled" type="checkbox">启用语音回复</label>
  <div class="api-fields"><label>默认音色<input id="voiceName" type="text" placeholder="zh-CN-XiaoyiNeural"></label>
  <label>语速<input id="voiceRate" type="text" placeholder="-10%"></label><label>音高<input id="voicePitch" type="text" placeholder="+4Hz"></label>
  <label>单条朗读字数<span class="number-with-unit"><input id="voiceChars" type="number" min="10" max="1000"><span class="number-unit">字</span></span></label></div></div>
  <div class="parameter-subgroup"><h4>语音识别</h4><label><input id="asrEnabled" type="checkbox">接收语音并转写</label><div class="api-fields">
  <label>识别模型<select id="asrModel"><option>tiny</option><option>base</option><option>small</option></select></label>
  <label>识别语言<select id="asrLanguage"><option value="zh">中文</option><option value="ja">日语</option><option value="en">英语</option><option value="auto">自动</option></select></label></div></div></div>
  <div class="parameter-actions"><button class="btn primary" id="voiceSave" disabled>保存语音参数</button><button class="btn" id="voiceTest" disabled>试听</button><audio id="voicePreview" controls hidden style="height:34px;max-width:100%"></audio></div>`);
  card('qqParameters','videoParameters',`<h3>热门推荐</h3><p class="note">发送“推荐几个热门视频”获取链接。每日分享仅限已允许的 QQ 对象，遵守启停、时段和频率。</p>
  <div class="row"><label><input id="videoEnabled" type="checkbox">启用热门推荐</label><label><input id="videoDaily" type="checkbox">每日自动分享</label><label>每次推荐条数 <span class="number-with-unit"><input id="videoCount" type="number" min="1" max="5" style="width:90px;min-width:0"><span class="number-unit">条</span></span></label></div>
  <div id="videoSchedule" class="parameter-schedule" hidden><label>每日分享时间 <input id="videoTime" type="time"></label><h4>分享对象</h4><div id="videoTargets" class="row"></div></div>
  <div class="parameter-actions"><button class="btn primary" id="videoSave" disabled>保存推荐设置</button></div>`);
  card('tab-api','modelLocal',`<div class="section-toolbar"><h2>本地能力组件</h2><button class="btn sm" id="capRefresh">刷新</button></div><p id="capStatus" class="note" role="status">正在读取…</p>
  <div class="row"><button class="btn" id="capInstall">安装／补齐语音与知识库模型</button></div><p class="note">模型保存在本机；未安装不影响文字聊天。</p><div id="capJobs" class="note"></div>`);
  let ready=false,loading=false,videoTargets=[];
  const controls=on=>['drawSave','voiceSave','voiceTest','videoSave'].forEach(id=>el(id).disabled=!on);
  async function refreshStatus(){
    try{
      const s=await api('/api/capabilities/status');
      el('capStatus').textContent=[['语音',s.capabilities.voice.ready],['本地识别',s.capabilities.asr.ready],['中文向量',s.embedding.ready],['绘图',s.capabilities.drawing.ready]].map(([k,v])=>k+'：'+(v?'就绪':'待配置')).join('　');
      el('capJobs').replaceChildren();
      for(const job of (s.jobs||[]).slice(0,3)){
        const row=document.createElement('p');row.textContent=job.label+' · '+job.detail;
        if(job.kind==='index'&&['queued','running'].includes(job.state)){
          const b=document.createElement('button');b.className='btn sm';b.textContent='取消';b.onclick=()=>run(b,async()=>{await post('/api/capabilities/cancel',{id:job.id});await refreshStatus();});row.append(' ',b);
        }
        el('capJobs').appendChild(row);
      }
    }catch(e){el('capStatus').textContent='状态读取失败：'+e.message;}
  }
  async function load(){
    if(loading)return;loading=true;ready=false;controls(false);
    try{
      const [r,q]=await Promise.all([api('/api/capabilities/config'),api('/api/qq/config')]);const c=r.config;
      for(const [id,value] of Object.entries({drawProvider:c.drawing.provider,drawBase:c.drawing.base_url,drawModel:c.drawing.model,drawSize:c.drawing.size,drawHour:c.drawing.max_per_hour,drawDay:c.drawing.max_per_day,voiceName:c.voice.voice,voiceRate:c.voice.rate,voicePitch:c.voice.pitch,voiceChars:c.voice.max_chars,asrModel:c.asr.model,asrLanguage:c.asr.language,videoCount:c.videos.count,videoTime:c.videos.daily_time}))el(id).value=value;
      for(const [id,value] of Object.entries({drawEnabled:c.drawing.enabled,voiceEnabled:c.voice.enabled,asrEnabled:c.asr.enabled,videoEnabled:c.videos.enabled,videoDaily:c.videos.daily_enabled}))el(id).checked=value;
      el('videoSchedule').hidden=!el('videoDaily').checked;
      el('drawKey').value='';el('drawKey').placeholder=c.drawing.has_key?'已配置，留空保留':'未配置';
      el('videoTargets').replaceChildren();videoTargets=[];
      const qc=q.config||q;
      for(const [kind,targets] of [['private_users',qc.privateUsers||[]],['groups',qc.groups||[]]])for(const id of targets){
        const label=document.createElement('label'),input=document.createElement('input');input.type='checkbox';input.checked=c.videos[kind].includes(id);label.append(input,(kind==='groups'?'群 ':'私聊 ')+id);el('videoTargets').append(label);videoTargets.push({kind,id,input});
      }
      if(!videoTargets.length)el('videoTargets').textContent='先在“连接 → QQ”添加允许的对象。';
      ready=true;controls(true);await refreshStatus();
    }catch(e){toast('读取能力配置失败：'+e.message,true);}finally{loading=false;}
  }
  async function run(button,fn){button.disabled=true;try{await fn();}catch(e){toast(e.message,true);}finally{button.disabled=!ready;}}
  const save=async body=>{if(!ready)throw Error('请先刷新并成功读取配置');await post('/api/capabilities/save',body);toast('已保存');await refreshStatus();};
  el('drawSave').onclick=()=>run(el('drawSave'),async()=>{await save({drawing:{enabled:el('drawEnabled').checked,provider:el('drawProvider').value,base_url:el('drawBase').value.trim(),model:el('drawModel').value.trim(),size:el('drawSize').value,max_per_hour:Number(el('drawHour').value),max_per_day:Number(el('drawDay').value)},drawing_key:el('drawKey').value});el('drawKey').value='';});
  el('voiceSave').onclick=()=>run(el('voiceSave'),()=>save({voice:{enabled:el('voiceEnabled').checked,voice:el('voiceName').value.trim(),rate:el('voiceRate').value.trim(),pitch:el('voicePitch').value.trim(),max_chars:Number(el('voiceChars').value)},asr:{enabled:el('asrEnabled').checked,model:el('asrModel').value,language:el('asrLanguage').value}}));
  el('voiceTest').onclick=()=>run(el('voiceTest'),async()=>{const r=await post('/api/capabilities/test');el('voicePreview').src=r.url;el('voicePreview').hidden=false;await el('voicePreview').play();});
  el('videoSave').onclick=()=>run(el('videoSave'),()=>save({videos:{enabled:el('videoEnabled').checked,count:Number(el('videoCount').value),daily_enabled:el('videoDaily').checked,daily_time:el('videoTime').value,private_users:videoTargets.filter(r=>r.kind==='private_users'&&r.input.checked).map(r=>r.id),groups:videoTargets.filter(r=>r.kind==='groups'&&r.input.checked).map(r=>r.id)}}));
  el('videoDaily').onchange=()=>{el('videoSchedule').hidden=!el('videoDaily').checked;};
  el('capRefresh').onclick=()=>load();
  el('capInstall').onclick=()=>run(el('capInstall'),async()=>{await post('/api/capabilities/install');toast('下载任务已启动，可在此查看进度');await refreshStatus();});
  document.querySelectorAll('nav button').forEach(b=>b.addEventListener('click',()=>{if(['api','config'].includes(b.dataset.tab)&&!ready)load();}));
  pollUi(refreshStatus,5000,()=>state.currentTab==='api');
  if(['api','config'].includes(location.hash.slice(1)))load();
})();
