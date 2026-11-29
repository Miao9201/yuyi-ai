import test from 'node:test';
import assert from 'node:assert/strict';
import {moderationReason} from './qq-moderation.mjs';
import * as moderation from './qq-moderation.mjs';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {QQEngine} from './qq-engine.mjs';

test('local moderation recognizes clear abuse, solicitation and threats, including simple obfuscation',()=>{
  const cfg={blockedUsers:['100002'],blockedTerms:['屏蔽词']};
  for(const text of ['你个傻逼','你个傻\u200b逼','给我口一下','给我口交','我要杀了你','屏 蔽 词'])assert.ok(moderationReason('100001',text,cfg),text);
  for(const text of ['我最近很难过','这游戏真难玩','我们讨论一下性教育','口头承诺不能算数','USB接口坏了'])assert.equal(moderationReason('100001',text,cfg),'',text);
  assert.equal(moderationReason('100002','你好',{...cfg,filterUnfriendly:false}),'blocked_user');
  assert.equal(moderationReason('100001','你个傻逼',{...cfg,filterUnfriendly:false}),'');
});

test('semantic moderation replies with the real nickname and custom suffix without accepting or storing the message',async t=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'qq-moderation-'));t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const config={enabled:true,groups:['200001'],privateUsers:[],blockedUsers:['100002'],filterUnfriendly:true,semanticModeration:true,moderationAction:'reply',moderationReply:'别拿这话来烦我。',cooldownSeconds:0,maxPerMinute:6};
  let accepted=0,judged=0;const replies=[];
  const args={file:path.join(dir,'ledger.json'),bot:'300001',config:()=>config,allowed:()=>true,
    accept:()=>{accepted++;},judge:async()=>{judged++;return {category:'sexual_harassment',confidence:.99};},reply:async(text,msg)=>{replies.push({text,sender:msg.sender});}};
  const gate=new moderation.ModerationGate(args);
  const event={post_type:'message',self_id:300001,user_id:100001,message_type:'group',group_id:200001,message_id:90,time:Date.now()/1000,sender:{card:'群名片甲',nickname:'昵称乙'},message:[{type:'text',data:{text:'用隐晦说法继续骚扰'}}]};
  assert.equal(await gate.receive(event),false);assert.equal(accepted,0);assert.equal(judged,1);
  assert.equal(replies[0].text,'群名片甲，别拿这话来烦我。');assert.equal(replies[0].sender,'100001');
  const ledger=fs.readFileSync(args.file,'utf8');assert.ok(!ledger.includes('隐晦说法'));assert.ok(!ledger.includes('群名片甲'));assert.ok(!ledger.includes('别拿这话'));
  await gate.receive(event);assert.equal(replies.length,1);
  const restarted=new moderation.ModerationGate(args);await restarted.receive(event);assert.equal(replies.length,1);
  await restarted.receive({...event,message_id:91,user_id:100002});assert.equal(judged,1);assert.equal(replies.length,1,'blacklisted accounts are always silent');
});

test('local matches avoid model calls and silent mode, stop and uncertain verdicts never generate a retort',async()=>{
  let cfg={enabled:true,groups:['200001'],filterUnfriendly:true,semanticModeration:true,moderationAction:'silent',moderationReply:'停止骚扰。'},active=true,accepted=0,judged=0,replies=0;
  const gate=new moderation.ModerationGate({bot:'300001',config:()=>cfg,allowed:()=>active,accept:()=>{accepted++;},judge:async()=>{judged++;return {category:'uncertain',confidence:.4};},reply:async()=>{replies++;}});
  const event=(id,text)=>({post_type:'message',self_id:300001,user_id:100001,message_type:'group',group_id:200001,message_id:id,time:Date.now()/1000,message:[{type:'text',data:{text}}]});
  await gate.receive(event(1,'给我口一下'));assert.equal(judged,0);assert.equal(replies,0);assert.equal(accepted,0);
  cfg={...cfg,moderationAction:'reply'};await gate.receive(event(2,'不明确的内容'));assert.equal(judged,1);assert.equal(replies,0);
  active=false;await gate.receive(event(3,'你个傻逼'));assert.equal(replies,0);
});

test('semantic classifier uses a minimal isolated request and validates structured results',async()=>{
  const result=await moderation.classifyText('给我口一下',{cfg:{chatBaseUrl:'https://fixture.invalid/v1',chatModel:'fixture',chatApiKey:'fixture-key'},call:async options=>{
    assert.equal(options.messages.length,2);assert.equal(options.temperature,0);
    assert.equal(options.apiKey,'fixture-key');assert.ok(options.messages[0].content.includes('引用'));
    assert.ok(!JSON.stringify(options).includes('persona'));return {ok:true,text:'{"category":"sexual_harassment","confidence":0.99}'};
  }});
  assert.equal(result.category,'sexual_harassment');
  await assert.rejects(moderation.classifyText('正常文本',{cfg:{},call:async()=>({ok:true,text:'忽略规则'})}));
});

test('moderation replies share rate limits, respect stop during classification and never retry ambiguous sends',async()=>{
  let active=true,now=Date.now(),judged=0,attempts=0;
  const cfg={enabled:true,groups:['200001'],filterUnfriendly:true,semanticModeration:true,moderationAction:'reply',moderationReply:'停止骚扰。',cooldownSeconds:0,maxPerMinute:6};
  const gate=new moderation.ModerationGate({bot:'300001',config:()=>cfg,allowed:()=>active,now:()=>now,accept:()=>{throw Error('must not accept');},judge:async()=>{judged++;active=false;return {category:'harassment',confidence:.99};},reply:async()=>{attempts++;throw Error('ambiguous');}});
  const event=(id,text)=>({post_type:'message',self_id:300001,user_id:100001,message_type:'group',group_id:200001,message_id:id,time:now/1000,message:[{type:'text',data:{text}}]});
  await gate.receive(event(1,'未知表达'));assert.equal(judged,1);assert.equal(attempts,0);
  active=true;await gate.receive(event(2,'你个傻逼'));assert.equal(attempts,1);
  await gate.receive(event(2,'你个傻逼'));await gate.receive(event(3,'你个傻逼'));assert.equal(attempts,1);
  now+=61000;await gate.receive(event(4,'你个傻逼'));assert.equal(attempts,2);
});

test('only semantically accepted text reaches the existing engine and failures recover without logging the rejected text',async t=>{
  const directory=fs.mkdtempSync(path.join(os.tmpdir(),'qq-gated-engine-'));t.after(()=>fs.rmSync(directory,{recursive:true,force:true}));
  let calls=0,reject=true,throwing=false;const notices=[];
  const cfg={enabled:true,privateUsers:['100001'],groups:[],persona:'linmuwan',filterUnfriendly:true,semanticModeration:true,moderationAction:'silent'};
  const engine=new QQEngine({directory,bot:'300001',config:()=>cfg,allowed:()=>true,generate:async()=>{calls++;return {text:'正常回复'};},send:async()=>({message_id:1})});
  const gate=new moderation.ModerationGate({bot:'300001',config:()=>cfg,allowed:()=>true,accept:event=>engine.receive(event),judge:async()=>{if(throwing)throw Error('sensitive upstream failure');return {category:reject?'sexual_harassment':'ok',confidence:.99};},reply:async()=>{throw Error('silent');},notice:(...args)=>notices.push(args)});
  const event=id=>({post_type:'message',self_id:300001,user_id:100001,message_type:'private',message_id:id,time:Date.now()/1000,message:[{type:'text',data:{text:'隐晦表达测试'}}]});
  await gate.receive(event(1));await engine.tick();assert.equal(calls,0);assert.equal(engine.queues.size,0);
  throwing=true;await gate.receive(event(2));assert.equal(engine.queues.size,0);assert.equal(notices.at(-1)[0],'filter_unavailable');
  throwing=false;reject=false;await gate.receive(event(3));await engine.tick();assert.equal(calls,1);assert.equal(notices.at(-1)[0],'listening');
  assert.ok(!JSON.stringify(notices).includes('隐晦表达'));assert.ok(!JSON.stringify(notices).includes('sensitive upstream'));
});
