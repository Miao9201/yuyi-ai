import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {QQEngine} from './qq-engine.mjs';

const cfg={enabled:true,privateUsers:['100001'],groups:['200001'],persona:'linmuwan',groupPersona:'linmuwan',privatePersonas:{},probability:0,cooldownSeconds:0,maxPerMinute:6,quietHours:[0,0],keywords:[]};
const event=(id=1,extra={})=>({post_type:'message',self_id:300001,user_id:100001,message_type:'private',message_id:id,time:Date.now()/1000,message:[{type:'text',data:{text:'你好'}}],...extra});

test('prepared capability metadata survives the queue and media is confirmed once',()=>fixture(async directory=>{
  const sent=[];
  const engine=new QQEngine({directory,bot:'300001',config:()=>cfg,allowed:()=>true,
    generate:async()=>({text:'晚安',capability:{voice:true,files:[]}}),
    prepare:async(job,checkpoint)=>{assert.equal(job.capability.voice,true);job.uploads=[{id:'voice',item:{type:'record',data:{file:'file:///fixture.wav'}}}];checkpoint();},
    send:async items=>{sent.push(items);return {message_id:sent.length};}});
  assert.equal(engine.receive(event(70)),true);await engine.tick();await engine.tick();
  assert.equal(sent.length,2);assert.equal(sent[1][0].type,'record');
  assert.equal([...engine.queues.values()][0].data.jobs[0].mediaConfirmed,true);
}));
async function fixture(run){
  const directory=fs.mkdtempSync(path.join(os.tmpdir(),'qq-engine-'));
  try{await run(directory);}finally{fs.rmSync(directory,{recursive:true,force:true});}
}

test('blocked senders and abusive text never enter queues, passive context, generation or delivery',()=>fixture(async directory=>{
  let config={...cfg,blockedUsers:['100002'],filterUnfriendly:true,blockedTerms:['测试拦截词']},calls=0;
  const engine=new QQEngine({directory,bot:'300001',config:()=>config,allowed:()=>true,generate:async()=>{calls++;return {text:'正常'};},send:async()=>({message_id:1})});
  const group=(id,text,extra={})=>event(id,{message_type:'group',group_id:200001,message:[{type:'at',data:{qq:'300001'}},{type:'text',data:{text}}],...extra});
  for(const message of [group(60,'你好',{user_id:100002}),group(61,'你个傻逼'),group(62,'给我口一下'),group(63,'测试拦截词')])assert.equal(engine.receive(message),false);
  await engine.tick();assert.equal(calls,0);assert.equal(engine.queues.size,0);
  assert.equal(engine.receive(group(64,'正常聊天')),true);
  config={...config,blockedUsers:['100001','100002']};await engine.tick();assert.equal(calls,0,'a new block must cancel already queued generation');
}));

test('a sender blocked while the model is generating is not sent or confirmed',()=>fixture(async directory=>{
  let config={...cfg,blockedUsers:[]},sent=0,confirmed=0;
  const engine=new QQEngine({directory,bot:'300001',config:()=>config,allowed:()=>true,
    generate:async()=>{config={...config,blockedUsers:['100001']};return {text:'不会发送'};},send:async()=>{sent++;return {message_id:1};},confirmed:async()=>{confirmed++;}});
  engine.receive(event(65));await engine.tick();assert.equal(sent,0);assert.equal(confirmed,0);
}));

test('member blocking uses immutable QQ ids, including pokes and approved private chats',()=>fixture(async directory=>{
  const config={...cfg,blockedUsers:['100001','100002']};let sent=0;
  const engine=new QQEngine({directory,bot:'300001',config:()=>config,allowed:()=>true,generate:async()=>({text:'正常回复'}),send:async()=>({message_id:++sent})});
  assert.equal(engine.receive(event(66)),false,'an approved private contact is still blocked');
  assert.equal(engine.receive({post_type:'notice',notice_type:'notify',sub_type:'poke',self_id:300001,user_id:100002,target_id:300001,group_id:200001,time:Date.now()/1000}),false);
  const group=(id,user_id,nickname)=>event(id,{user_id,message_type:'group',group_id:200001,sender:{nickname},message:[{type:'at',data:{qq:300001}},{type:'text',data:{text:'你好'}}]});
  assert.equal(engine.receive(group(67,100002,'原来的昵称')),false);
  assert.equal(engine.receive(group(68,100002,'改了新昵称')),false);
  assert.equal(engine.receive(group(69,100003,'原来的昵称')),true,'a different account with the same nickname is allowed');
  await engine.tick();assert.equal(sent,1);
}));

test('group pokes generate and send with the chosen shared persona, deduplicate and respect stop and group scope',()=>fixture(async directory=>{
  let allowed=true,sent=0;const seen=[];
  const engine=new QQEngine({directory,bot:'300001',config:()=>({...cfg,activeHourSlots:[]}),allowed:()=>allowed,
    generate:async(msg,job)=>{seen.push({msg,persona:job.persona});return {text:'戳我干嘛呀'};},send:async()=>({message_id:++sent})});
  const poke={post_type:'notice',notice_type:'notify',sub_type:'poke',self_id:300001,user_id:100001,target_id:300001,group_id:200001,time:Date.now()/1000};
  assert.equal(engine.receive({...poke,group_id:200002}),false);
  assert.equal(engine.receive({...poke,target_id:100002}),false);
  assert.equal(engine.receive(poke),true);assert.equal(engine.receive({...poke}),false);
  await engine.tick();assert.equal(sent,1);assert.equal(seen[0].persona,'linmuwan');
  assert.equal(seen[0].msg.qq.eventType,'poke');assert.match(seen[0].msg.item_list[0].text_item.text,/戳/);
  const restarted=new QQEngine({directory,bot:'300001',config:()=>cfg,allowed:()=>allowed,generate:async()=>{throw Error('unexpected replay');},send:async()=>{throw Error('unexpected resend');}});
  assert.equal(restarted.receive(poke),false);await restarted.tick();
  allowed=false;assert.equal(engine.receive({...poke,time:poke.time+1}),false);assert.equal(sent,1);
}));

test('an image followed by an explicit mention is associated only within the same recent sender and room',()=>fixture(async directory=>{
  let now=Date.now();const seen=[];
  const engine=new QQEngine({directory,bot:'300001',config:()=>cfg,allowed:()=>true,now:()=>now,
    generate:async msg=>{seen.push(msg);return {text:'看到了'};},send:async()=>({message_id:1})});
  const group=(id,text='',extra={})=>event(id,{message_type:'group',group_id:200001,time:now/1000,message:[{type:'text',data:{text}},...extra.message||[]],...Object.fromEntries(Object.entries(extra).filter(([k])=>k!=='message'))});
  engine.receive(group(80,'',{message:[{type:'image',data:{url:'https://gchat.qpic.cn/fixture.png',file:'image-id'}}]}));
  engine.receive(group(81,'这张图是什么',{user_id:100002,message:[{type:'at',data:{qq:'300001'}}]}));await engine.tick();
  assert.equal(seen.at(-1).item_list.filter(i=>i.type===2).length,0,'must not attach another sender image');
  engine.receive(group(82,'',{message:[{type:'at',data:{qq:'300001'}}]}));await engine.tick();
  assert.equal(seen.at(-1).item_list.filter(i=>i.type===2).length,1);
  assert.equal(seen.at(-1).qq.imageReference,'recent');
  now+=121000;engine.receive(group(83,'这张图是什么',{message:[{type:'at',data:{qq:'300001'}}]}));await engine.tick();
  assert.equal(seen.at(-1).item_list.filter(i=>i.type===2).length,0,'expired source images must not be refreshed by later mentions');
}));

test('recent image references do not cross groups or survive a group connection restart',()=>fixture(async directory=>{
  const config={...cfg,groups:['200001','200002']},seen=[];
  const args={directory,bot:'300001',config:()=>config,allowed:()=>true,generate:async msg=>{seen.push(msg);return {text:'在呢'};},send:async()=>({message_id:1})};
  let engine=new QQEngine(args);
  engine.receive(event(90,{message_type:'group',group_id:200001,message:[{type:'image',data:{url:'https://gchat.qpic.cn/source.png'}}]}));
  const mention=(id,group_id)=>event(id,{message_type:'group',group_id,message:[{type:'at',data:{qq:'300001'}}]});
  engine.receive(mention(91,200002));await engine.tick();assert.equal(seen.at(-1).item_list.filter(i=>i.type===2).length,0);
  engine=new QQEngine(args);engine.receive(mention(92,200001));await engine.tick();assert.equal(seen.at(-1).item_list.filter(i=>i.type===2).length,0);
}));

test('saved hour slots control actual group generation and quiet hours still allow mentions',()=>fixture(async directory=>{
  let config={...cfg,probability:1,activeHourSlots:[]},generated=0,sent=0;
  const engine=new QQEngine({directory,bot:'300001',config:()=>config,allowed:()=>true,random:()=>0,
    generate:async()=>{generated++;return {text:'收到'};},send:async()=>({message_id:++sent})});
  const group=id=>event(id,{message_type:'group',group_id:200001});
  assert.equal(engine.receive(group(51)),false);await engine.tick();assert.equal(generated,0);
  config={...config,activeHourSlots:Array.from({length:24},(_,i)=>i)};
  assert.equal(engine.receive(group(52)),true);await engine.tick();assert.equal(sent,1);
  config={...config,activeHourSlots:[]};
  const addressed={...group(53),message:[{type:'at',data:{qq:'300001'}},{type:'text',data:{text:'在吗'}}]};
  assert.equal(engine.receive(addressed),true);await engine.tick();assert.equal(sent,2);
}));
test('private reply survives restart and deduplicates; unapproved chats never create queues',()=>fixture(async directory=>{
  const sent=[];let config=structuredClone(cfg);
  const args={directory,bot:'300001',config:()=>config,allowed:()=>true,generate:async()=>({text:'在画画',media:[]}),send:async(items)=>{sent.push(items);return {message_id:9};}};
  let engine=new QQEngine(args);
  assert.equal(engine.receive(event(1,{user_id:100002})),false);
  assert.equal(engine.receive(event()),true);await engine.tick();assert.equal(sent.length,1);
  engine=new QQEngine(args);assert.equal(engine.receive(event()),false);await engine.tick();assert.equal(sent.length,1);
  assert.equal(fs.readdirSync(directory).filter(f=>f.endsWith('.json')).length,1);
}));
test('group mentions obey whitelist, receive dedup and speaker context; stop prevents send',()=>fixture(async directory=>{
  let enabled=true,seen='';const sent=[];
  const engine=new QQEngine({directory,bot:'300001',config:()=>cfg,allowed:()=>enabled,
    generate:async(msg)=>{seen=msg.item_list[0].text_item.text;enabled=false;return {text:'收到'};},send:async(items)=>sent.push(items)});
  const group=event(2,{message_type:'group',group_id:200001,sender:{nickname:'甲'},message:[{type:'at',data:{qq:300001}},{type:'text',data:{text:'在吗'}}]});
  assert.equal(engine.receive({...group,group_id:200002}),false);
  assert.equal(engine.receive(group),true);await engine.tick();assert.match(seen,/甲/);assert.equal(sent.length,0);
  assert.equal(engine.receive(group),false);
}));
test('ambiguous sends never repeat; later messages still work; media partial keeps text receipt',()=>fixture(async directory=>{
  let fail=true,calls=0;
  const engine=new QQEngine({directory,bot:'300001',config:()=>cfg,allowed:()=>true,
    generate:async()=>({text:'给你',media:[{id:'fixture'}]}),prepare:async(job)=>{job.uploads=[{id:'fixture',item:{type:'image',data:{file:'fixture'}}}];},
    send:async()=>{calls++;if(fail&&calls===2)throw Error('uncertain');return {message_id:calls};}});
  engine.receive(event(1));await engine.tick();assert.equal(engine.queues.values().next().value.data.jobs[0].phase,'partial');
  await engine.tick();assert.equal(calls,2);fail=false;engine.receive(event(2));await engine.tick();assert.equal(calls,4);
}));
test('untriggered group replay cannot reroll probability; persona changes cancel pending work',()=>fixture(async directory=>{
  let config=structuredClone(cfg),calls=0;
  const engine=new QQEngine({directory,bot:'300001',config:()=>config,allowed:()=>true,generate:async()=>{calls++;return {text:'hi'};},send:async()=>({message_id:3})});
  const group=event(3,{message_type:'group',group_id:200001});assert.equal(engine.receive(group),false);
  config={...config,probability:1};assert.equal(engine.receive(group),false);
  engine.receive(event(4));config={...config,persona:'another'};await engine.tick();assert.equal(calls,0);
}));
test('restart resumes saved private work without requiring a new incoming event',()=>fixture(async directory=>{
  let active=true,calls=0;
  const args={directory,bot:'300001',config:()=>cfg,allowed:()=>active,generate:async()=>{active=false;return {text:'saved'};},send:async()=>{calls++;return {message_id:7};}};
  const first=new QQEngine(args);first.receive(event(8));await first.tick();active=true;
  const second=new QQEngine(args);await second.tick();assert.equal(calls,1);
}));
test('restart cancels pending group work and keeps dedup without blocking new mentions',()=>fixture(async directory=>{
  let active=true,calls=0;
  const args={directory,bot:'300001',config:()=>cfg,allowed:()=>active,
    generate:async()=>{active=false;return {text:'saved'};},send:async()=>{calls++;return {message_id:7};}};
  const group=event(10,{message_type:'group',group_id:200001,message:[{type:'at',data:{qq:300001}},{type:'text',data:{text:'在吗'}}]});
  const first=new QQEngine(args);first.receive(group);await first.tick();active=true;
  const second=new QQEngine({...args,generate:async()=>({text:'new'})});await second.tick();
  assert.equal(calls,0);assert.equal(second.receive(group),false);
  assert.equal(second.queues.values().next().value.data.jobs[0].phase,'cancelled');
  assert.equal(second.receive({...group,message_id:11}),true);await second.tick();assert.equal(calls,1);
}));
