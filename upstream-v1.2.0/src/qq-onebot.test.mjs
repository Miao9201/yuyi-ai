import test from 'node:test';
import assert from 'node:assert/strict';
import {OneBotClient,parseEvent} from './qq-onebot.mjs';
import {InboundAudio} from './multimodal-client.mjs';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

class Socket extends EventTarget {
  static instance;
  constructor(url){super();this.url=url;this.readyState=0;Socket.instance=this;queueMicrotask(()=>{this.readyState=1;this.dispatchEvent(new Event('open'));});}
  send(text){this.last=JSON.parse(text);}
  respond(value){this.dispatchEvent(new MessageEvent('message',{data:JSON.stringify(value)}));}
  close(){this.readyState=3;this.dispatchEvent(new Event('close'));}
}

test('incoming voice crosses the real authenticated client and uses bounded audio data, not arbitrary file paths',async()=>{
  const folder=fs.mkdtempSync(path.join(os.tmpdir(),'qq-record-'));
  const client=new OneBotClient('ws://127.0.0.1:3001/','fixture-token',{WebSocketImpl:Socket,timeoutMs:100});await client.connect();
  try{
    const cfg={enabled:true,privateUsers:['100001'],groups:[],blockedUsers:[]};let transcribed=false;
    const audio=new InboundAudio({directory:path.join(folder,'tasks'),file:path.join(folder,'seen.json'),bot:'300001',config:()=>cfg,allowed:()=>true,roots:[],onebot:client,call:async(action,input)=>{
      assert.equal(action,'asr');assert.equal(fs.readFileSync(input.file,'utf8'),'RIFFfixture');transcribed=true;return {text:'说一句话'};
    }});
    const pending=audio.prepare({post_type:'message',self_id:300001,user_id:100001,message_id:123,time:Date.now()/1000,message_type:'private',message:[{type:'record',data:{file:'record-id'}}]});
    assert.equal(Socket.instance.last?.action,'get_record');
    Socket.instance.respond({status:'ok',retcode:0,data:{file:'/outside/never-read',base64:Buffer.from('RIFFfixture').toString('base64')},echo:Socket.instance.last.echo});
    const event=await pending;assert.equal(transcribed,true);assert.equal(event.message.at(-1).data.text,'说一句话');
    assert.equal(fs.readdirSync(path.join(folder,'tasks')).length,0);
  }finally{client.close();fs.rmSync(folder,{recursive:true,force:true});}
});

test('the scoped media pipeline can read a quoted message through the existing authenticated client',async()=>{
  const client=new OneBotClient('ws://127.0.0.1:3001/','fixture-token',{WebSocketImpl:Socket,timeoutMs:100});await client.connect();
  try{
    const pending=client.call('get_msg',{message_id:'88'});
    assert.equal(Socket.instance.last.action,'get_msg');
    Socket.instance.respond({status:'ok',retcode:0,data:{message_id:88,message_type:'group',group_id:200001,message:[]},echo:Socket.instance.last.echo});
    assert.equal((await pending).message_id,88);
  }finally{client.close();}
});
test('larger record responses are allowed only for pending record calls, while ordinary event limits remain',async()=>{
  const client=new OneBotClient('ws://127.0.0.1:3001/','fixture-token',{WebSocketImpl:Socket,timeoutMs:100});await client.connect();
  try{
    const base64=Buffer.alloc(2*1024*1024).toString('base64');
    const pending=client.call('get_record',{file:'record-id',out_format:'wav'});
    Socket.instance.respond({status:'ok',retcode:0,data:{base64},echo:Socket.instance.last.echo});
    assert.equal((await pending).base64.length,base64.length);
    assert.throws(()=>parseEvent(JSON.stringify({post_type:'message',payload:base64})),/过大/);
  }finally{client.close();}
});
test('connects only to loopback, correlates echoes and forwards events',async()=>{
  assert.throws(()=>new OneBotClient('ws://example.com:3001/','secret'),/本机/);
  const events=[],client=new OneBotClient('ws://127.0.0.1:3001/','fixture-token',{WebSocketImpl:Socket,onEvent:e=>events.push(e),timeoutMs:100});
  await client.connect();assert.match(Socket.instance.url,/access_token=fixture-token/);
  const pending=client.call('get_login_info');const echo=Socket.instance.last.echo;
  Socket.instance.respond({status:'ok',retcode:0,data:{user_id:300001},echo:'another-call'});
  Socket.instance.respond({post_type:'message',message_type:'private',user_id:100001});assert.equal(events.length,1);
  Socket.instance.respond({status:'ok',retcode:0,data:{user_id:300001},echo});
  assert.equal((await pending).user_id,300001);client.close();
});
test('failed/ambiguous sends do not retry; disconnect rejects pending requests',async()=>{
  const client=new OneBotClient('ws://127.0.0.1:3001/','fixture-token',{WebSocketImpl:Socket,timeoutMs:15});await client.connect();
  await assert.rejects(client.call('delete_msg'),/不允许/);
  const timeout=client.call('send_private_msg',{user_id:'100001',message:[]});
  await assert.rejects(timeout,e=>e.ambiguous===true&&!e.message.includes('fixture-token'));
  const pending=client.call('get_status');Socket.instance.close();await assert.rejects(pending,/断开/);
  await assert.rejects(client.call('get_status'),e=>e.beforeSend===true);client.close();
});
test('64 bit identifiers remain exact and malformed/oversized input is rejected',()=>{
  assert.equal(parseEvent('{"message_id":9007199254740993123,"time":1000}').message_id,'9007199254740993123');
  assert.throws(()=>parseEvent('not JSON'));
  assert.throws(()=>parseEvent('x'.repeat(2*1024*1024+1)),/过大/);
});
test('a delayed close from an old socket cannot cancel a new connection',async()=>{
  const client=new OneBotClient('ws://127.0.0.1:3001/','fixture-token',{WebSocketImpl:Socket,timeoutMs:100});
  await client.connect();const old=Socket.instance;old.readyState=3;
  await client.connect();const current=Socket.instance,pending=client.call('get_status');
  old.dispatchEvent(new Event('close'));
  current.respond({status:'ok',retcode:0,data:{online:true},echo:current.last.echo});
  assert.equal((await pending).online,true);client.close();
});
