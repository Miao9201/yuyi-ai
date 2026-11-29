export function scheduleDaily(engine,video,{now=Date.now()}={}){
  const cfg=engine.config();
  if(!engine.allowed()||!cfg.enabled||!video?.enabled||!video.daily_enabled)return 0;
  const date=new Date(now),clock=`${String(date.getHours()).padStart(2,'0')}:${String(date.getMinutes()).padStart(2,'0')}`;
  if(clock!==video.daily_time)return 0;
  const day=`${date.getFullYear()}-${date.getMonth()+1}-${date.getDate()}`,hour=date.getHours();let count=0;
  for(const [kind,targets] of [['private',video.private_users],['group',video.groups]])for(const peer of targets||[]){
    if(!cfg[kind==='private'?'privateUsers':'groups']?.includes(peer)||cfg.blockedUsers?.includes(peer))continue;
    if(kind==='group'){
      const slots=cfg.activeHourSlots;
      if(Array.isArray(slots)&&!slots.includes(hour))continue;
      if(!Array.isArray(slots)){
        const [a,b]=cfg.activeHours||[0,24],[q,r]=cfg.quietHours||[0,7];
        const inside=(x,y)=>x!==y&&(x<y?hour>=x&&hour<y:hour>=x||hour<y);
        if(a!==b&&!inside(a,b)||inside(q,r))continue;
      }
    }
    const msg={scope:`qq:${engine.bot}:${kind}:${peer}`,kind,peer,sender:engine.bot,senderName:'定时分享',bot:engine.bot,
      text:'热门视频',at:now,mentioned:true,images:[],key:'daily:'+day,eventType:'scheduled'};
    const queue=engine.queue(msg);
    if(queue.data.jobs.some(j=>j.key===msg.key)||queue.data.jobs.some(j=>['queued','prepared','generating'].includes(j.phase)))continue;
    if(!engine.policy.decide(msg,cfg,{now}).reply)continue;
    const input={message_type:1,from_user_id:msg.scope,message_id:msg.key,create_time_ms:now,qq:msg,item_list:[{type:1,text_item:{text:'热门视频'}}]};
    queue.receive([input],'',engine.persona(msg,cfg));count++;
  }
  return count;
}
