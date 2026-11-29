import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {voiceRequested,drawSubject,capabilityReply,InboundAudio,sentVideoIds,videoRequested,recentVideoContext} from './multimodal-client.mjs';

test('capability intent excludes refusals and keeps drawing input independent of memories',async()=>{
  assert.equal(voiceRequested('用语音说晚安'),true);assert.equal(voiceRequested('不要发语音'),false);
  assert.equal(voiceRequested('/语音 晚安'),true);assert.equal(voiceRequested('/语音'),true);
  assert.equal(voiceRequested('说明里的/语音'),false);
  assert.equal(drawSubject('帮我画一张日落'),'日落');assert.equal(drawSubject('不要画图'),null);
  let body;
  const reply=await capabilityReply('画图 一只猫',{taskId:'task',scope:'qq:fixture',call:async(action,input)=>{body=input;return {file:'/fixture.png'};}});
  assert.equal(reply.handled,true);assert.equal(reply.capability.files[0].type,'image');
  assert.deepEqual(Object.keys(body).sort(),['prompt','scope','task_id']);
});

test('video exclusions survive persisted jobs and remain specific to confirmed persona',async()=>{
  const jobs=JSON.parse(JSON.stringify([{persona:'a',phase:'sent',capability:{video_ids:['BV-a']}},{persona:'b',phase:'sent',capability:{video_ids:['BV-b']}},{persona:'a',phase:'prepared',capability:{video_ids:['BV-pending']}}]));
  let body;
  await capabilityReply('推荐几个视频',{exclude:sentVideoIds(jobs,'a'),call:async(action,input)=>{body=input;return {items:[]};}});
  assert.deepEqual(body.exclude,['BV-a']);
});

test('voice-prefixed and natural video requests use real recommendations immediately',async()=>{
  for(const text of ['/语音 推荐几个热门视频','帮我推荐几个热门视频吧','直接推几个热门视频给我','给我推荐一些视频']){
    let action;
    const reply=await capabilityReply(text,{call:async name=>{action=name;return {items:[{id:'BV1234567890',title:'真实热门标题',author:'作者',url:'https://www.bilibili.com/video/BV1234567890'}]};}});
    assert.equal(action,'videos',text);assert.equal(reply.handled,true);assert.match(reply.text,/https:\/\/www.bilibili.com\/video\/BV/);
    if(text.startsWith('/语音'))assert.equal(reply.capability.voice,true);
  }
  assert.equal(videoRequested('不要推荐热门视频'),false);assert.equal(videoRequested('我昨天看了热门视频'),false);
  assert.equal(videoRequested('给我热门视频'),true);
});

test('bot names and colloquial video requests route to links, while statements and refusals do not',async()=>{
  for(const text of ['ds推荐点视频给我看看','DS，给我推荐几个好看的视频呗','@鲸鱼娘 推荐一点视频给我看','/语音 ds推荐点视频给我看看','小测试，帮我推荐些有趣的视频看看']){
    let called=false;
    const result=await capabilityReply(text,{aliases:['小测试'],call:async()=>{called=true;return {items:[{id:'BV1234567890',title:'测试',author:'测试',url:'https://www.bilibili.com/video/BV1234567890'}]};}});
    assert.equal(called,true,text);assert.equal(result.capability.kind,'videos');
  }
  for(const text of ['ds不要推荐视频','鲸鱼娘我昨天看了视频','ds推荐点视频这句话是什么意思','别人让ds推荐视频','dsomething推荐视频'])assert.equal(videoRequested(text),false,text);
  assert.equal(videoRequested('推荐点视频给我看看',{aliases:['推荐']}),true);
});

test('a short video follow-up is scoped to the same sender, chat, persona and recent confirmed request',async()=>{
  const job={key:'new',persona:'role',at:200000,msg:{from_user_id:'room',qq:{sender:'100001'}}};
  const old={key:'old',persona:'role',phase:'sent',at:190000,msg:{from_user_id:'room',qq:{sender:'100001',text:'ds推荐点视频给我看看'}}};
  assert.equal(recentVideoContext([old,job],job),true);
  for(const changed of [{persona:'other'},{at:1},{phase:'queued'},{msg:{...old.msg,from_user_id:'another'}},{msg:{...old.msg,qq:{...old.msg.qq,sender:'100002'}}}])assert.equal(recentVideoContext([{...old,...changed},job],job),false);
  let calls=0;
  assert.equal((await capabilityReply('要',{recentVideo:true,call:async()=>{calls++;return {items:[]};}})).handled,true);
  assert.equal((await capabilityReply('要',{aliases:['要'],recentVideo:true,call:async()=>({items:[]})})).handled,true);
  assert.equal((await capabilityReply('要',{recentVideo:false,call:async()=>{calls++;}})).handled,false);
  assert.equal(calls,1);
});

test('a missing optional service gives a truthful response instead of generated success',async()=>{
  const reply=await capabilityReply('/画图 一只猫',{taskId:'task',scope:'fixture',call:async()=>{throw Error('请先配置绘图接口');}});
  assert.match(reply.text,/没|配置|就绪/);assert.equal(reply.capability?.files?.length||0,0);
});

test('QQ audio verifies sender and cache roots before transcribing and deduplicates received events',async()=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'yuyi-audio-'));
  try{
    const cache=path.join(dir,'cache');fs.mkdirSync(cache);fs.writeFileSync(path.join(cache,'sample.wav'),'fixture');let called=0;
    const cfg={enabled:true,privateUsers:['100001'],groups:[],blockedUsers:['100002']};
    const reader=new InboundAudio({directory:path.join(dir,'tasks'),file:path.join(dir,'seen.json'),bot:'300001',config:()=>cfg,allowed:()=>true,roots:[cache],onebot:{call:async()=>({file:path.join(cache,'sample.wav')})},call:async()=>{called++;return {text:'今天开心吗'};}});
    const event={post_type:'message',message_type:'private',self_id:300001,user_id:100001,message_id:1,time:Date.now()/1000,message:[{type:'record',data:{file:'token'}}]};
    assert.equal(await reader.prepare({...event,user_id:100002}),null);assert.equal(called,0);
    const result=await reader.prepare(event);assert.equal(result.message[0].data.text,'今天开心吗');assert.equal(called,1);
    assert.equal(await reader.prepare(event),null);assert.equal(called,1);
    assert.equal(fs.readdirSync(path.join(dir,'tasks')).length,0);
  }finally{fs.rmSync(dir,{recursive:true,force:true});}
});
