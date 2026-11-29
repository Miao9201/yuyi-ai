(() => {
  'use strict';
  const root=document.getElementById('tab-memory');if(!root)return;
  const memories=root.querySelector('.memory-card'),tabs=document.createElement('div'),panel=document.createElement('div');
  tabs.className='tabs-inline';tabs.innerHTML='<button class="chip active" id="knowledgeChatTab">对话记忆</button><button class="chip" id="knowledgeSourcesTab">知识库</button>';
  panel.className='card hide';panel.id='knowledgePanel';panel.innerHTML=`<h2>知识库</h2><p class="note">外部笔记按当前用户与人设使用；不修改原文件。导入聊天沿用“人设 → 从聊天记录导入”。</p>
  <div class="row"><label>用户与人设 <select id="knowledgeScope"></select></label><button class="btn sm" id="knowledgeReload">刷新</button></div>
  <div class="row" style="margin-top:14px"><input id="knowledgePath" type="text" placeholder="Markdown / TXT 笔记文件夹" style="flex:1"><button class="btn" id="knowledgePick">选择文件夹</button><button class="btn primary" id="knowledgeAdd" disabled>添加来源</button></div>
  <p id="knowledgeStatus" class="note" role="status"></p><div id="knowledgeSources" class="list"></div>
  <div class="row" style="margin-top:14px"><button class="btn" id="knowledgeIndex" disabled>更新索引</button><span class="note">后台增量更新；删除和停用立即停止召回。</span></div>
  <div class="row" style="margin-top:18px"><input id="knowledgeQuery" type="text" maxlength="200" placeholder="试查知识与来源" style="flex:1"><button class="btn" id="knowledgeSearch" disabled>试查</button></div><div id="knowledgeResults"></div>`;
  root.prepend(tabs);root.append(panel);
  const el=id=>document.getElementById(id);let scopes=[],scope=null,version=0,ready=false;
  const body=()=>({account:scope?.account||'',persona:scope?.persona||''});
  const controls=()=>['knowledgeAdd','knowledgeIndex','knowledgeSearch'].forEach(id=>el(id).disabled=!ready);
  function show(knowledge){memories.classList.toggle('hide',knowledge);panel.classList.toggle('hide',!knowledge);el('knowledgeChatTab').classList.toggle('active',!knowledge);el('knowledgeSourcesTab').classList.toggle('active',knowledge);if(knowledge)loadScopes();}
  async function run(button,fn){button.disabled=true;try{await fn();}catch(e){toast(e.message,true);}finally{button.disabled=false;controls();}}
  async function loadSources(){
    const request=++version;ready=false;controls();el('knowledgeResults').replaceChildren();
    if(!scope||!scope.ready){el('knowledgeStatus').textContent='请选择已连接的用户与人设';el('knowledgeSources').replaceChildren();return;}
    try{
      const result=await post('/api/knowledge/list',body());if(request!==version)return;
      el('knowledgeSources').replaceChildren();
      for(const source of result.sources){
        const row=document.createElement('div');row.className='item';const info=document.createElement('div'),title=document.createElement('strong'),path=document.createElement('div');
        title.textContent=source.name;path.textContent=source.path;path.className='note';info.append(title,path);row.append(info);
        const ops=document.createElement('div');ops.className='row';
        const enable=document.createElement('button');enable.className='btn sm';enable.textContent=source.enabled?'停用':'启用';enable.onclick=()=>run(enable,async()=>{await post('/api/knowledge/update',{...body(),id:source.id,enabled:!source.enabled});await loadSources();});
        const remove=document.createElement('button');remove.className='btn sm danger';remove.textContent='移除';remove.onclick=()=>run(remove,async()=>{await post('/api/knowledge/delete',{...body(),id:source.id});await loadSources();});ops.append(enable,remove);row.append(ops);el('knowledgeSources').append(row);
      }
      if(!result.sources.length)el('knowledgeSources').textContent='尚未添加笔记文件夹。';
      el('knowledgeStatus').textContent=(result.model_ready?'中文向量就绪':'使用关键词检索，向量模型可在“模型与组件”中安装')+' · '+(result.status.state==='ready'?'已索引 '+result.status.parts+' 段':'尚未更新索引');ready=true;
    }catch(e){if(request===version)el('knowledgeStatus').textContent='读取失败：'+e.message;}finally{if(request===version)controls();}
  }
  async function loadScopes(){
    try{
      const r=await api('/api/memory/scopes');scopes=r.scopes;const previous=JSON.stringify(body());el('knowledgeScope').replaceChildren();
      scopes.forEach((s,i)=>{const option=document.createElement('option');option.value=String(i);option.textContent=s.label;el('knowledgeScope').append(option);});
      const i=scopes.findIndex(s=>JSON.stringify({account:s.account||'',persona:s.persona})===previous);scope=scopes[i<0?0:i];el('knowledgeScope').value=String(i<0?0:i);await loadSources();
    }catch(e){ready=false;controls();el('knowledgeStatus').textContent='读取范围失败：'+e.message;}
  }
  el('knowledgeChatTab').onclick=()=>show(false);el('knowledgeSourcesTab').onclick=()=>show(true);
  el('knowledgeScope').onchange=()=>{scope=scopes[Number(el('knowledgeScope').value)];loadSources();};
  el('knowledgeReload').onclick=()=>loadScopes();
  el('knowledgePick').onclick=()=>run(el('knowledgePick'),async()=>{if(!scope)throw Error('先选择用户与人设');const r=await post('/api/knowledge/pick',body());if(r.path)el('knowledgePath').value=r.path;});
  el('knowledgeAdd').onclick=()=>run(el('knowledgeAdd'),async()=>{if(!ready)throw Error('先成功读取来源');await post('/api/knowledge/add',{...body(),path:el('knowledgePath').value.trim()});el('knowledgePath').value='';await loadSources();toast('来源已添加，正在后台更新索引');await post('/api/knowledge/reindex',body());});
  el('knowledgeIndex').onclick=()=>run(el('knowledgeIndex'),async()=>{await post('/api/knowledge/reindex',body());toast('索引任务已启动，可在“模型与组件”中查看或取消');});
  el('knowledgeSearch').onclick=()=>run(el('knowledgeSearch'),async()=>{const r=await post('/api/knowledge/search',{...body(),query:el('knowledgeQuery').value});el('knowledgeResults').replaceChildren();for(const item of r.items){const box=document.createElement('pre');box.textContent=item.source+'\n'+item.text;el('knowledgeResults').append(box);}if(!r.items.length)el('knowledgeResults').textContent='没有找到相关资料。';});
})();
