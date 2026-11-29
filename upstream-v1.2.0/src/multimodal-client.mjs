import {personaLayers} from './persona-layers.mjs';
import {personaFile} from './persona.js';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {execFile} from 'node:child_process';
import {normalizeEvent} from './qq-policy.mjs';

const LOCAL=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
export function capabilityFlags(){
  try{
    const cfg=JSON.parse(fs.readFileSync(path.join(LOCAL,'data/capabilities/config.json'),'utf8'));
    return {videos:cfg.videos?.enabled!==false,drawing:!!(cfg.drawing?.enabled&&cfg.drawing?.model&&cfg.drawing?.base_url&&(process.env.YUYI_DRAWING_API_KEY||process.env.YUYI_DRAWING_API_KEY_FILE||fs.existsSync(path.join(LOCAL,'data/capabilities/drawing-key.dpapi'))))};
  }catch(error){return {drawing:false,videos:error.code==='ENOENT'};}
}
export const taskId=(scope,key)=>createHash('sha256').update(scope+'|'+key).digest('hex').slice(0,40);
export function capability(action,body={},allowed=()=>true){
  return new Promise((resolve,reject)=>{
    if(!allowed())return reject(Error('已停止本次任务'));
    const child=execFile(process.env.WX_DESKTOP_PYTHON||'python',['-X','utf8',path.join(LOCAL,'multimodal_service.py'),action],{cwd:LOCAL,windowsHide:true,timeout:180000,maxBuffer:2*1024*1024},(error,stdout)=>{
      clearInterval(timer);
      if(!allowed())return reject(Error('已停止本次任务'));
      let result;try{result=JSON.parse(stdout);}catch{return reject(Error('可选能力服务暂时不可用'));}
      if(error||result.ok===false||result.error)return reject(Error(result.error||'可选能力服务暂时不可用'));
      resolve(result);
    });
    const timer=setInterval(()=>{if(!allowed())child.kill();},500);
    child.stdin.on('error',()=>{});child.stdin.end(JSON.stringify(body));
  });
}
export function voiceRequested(text){
  return !/(别|不要|不用|不想|不许).{0,4}语音/.test(text)&&/(?:^\s*\/语音(?:\s|$))|(?:发|来|说)(?:一?[条个])?语音|用语音|语音说|想听你说话/.test(text);
}
export const sentVideoIds=(jobs,persona)=>jobs.filter(j=>j.persona===persona&&j.phase==='sent').flatMap(j=>j.capability?.video_ids||[]).slice(-200);
const VIDEO_NAMES=['DeepSeek','DS','鲸鱼娘','大肥鱼','肥鱼','小鲸鱼','林慕婉'];
function videoText(text,aliases=[],stripName=true){
  let raw=String(text||'').trim().replace(/^\/语音(?:\s|$)/,'').replace(/^\//,'').trim();
  const names=[...new Set([...VIDEO_NAMES,...aliases].filter(n=>typeof n==='string'&&n.trim()).map(n=>n.trim()))].sort((a,b)=>b.length-a.length);
  const escaped=names.map(n=>n.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|');
  if(stripName)raw=raw.replace(new RegExp('^@?(?:'+escaped+')(?![a-zA-Z0-9_])[\\s，,：:、！!～~]*','i'),'');
  return raw.replace(/[吧呀哦呢嘛啦呗喔！!。？?，,～~\s]+$/,'').trim();
}
export function videoRequested(text,{aliases=[]}={}){
  const original=videoText(text,[],false);
  if(/(?:不要|别|不用|不想).{0,8}(?:视频|推荐|刷)/.test(original))return false;
  return [original,videoText(text,aliases)].some(raw=>/^(?:给我|帮我|来点|来几个)?(?:刷视频|热门视频|刷会儿视频|看视频)$/.test(raw)||/^(?:请|麻烦|能不能|可不可以|可以)?(?:你)?\s*(?:帮我|给我|直接|来)?\s*(?:推荐|推|发|分享)[^。！？!?\n]{0,40}?视频(?:给我)?(?:看|看看|看一下|瞅瞅)?$/.test(raw));
}
export function recentVideoContext(jobs,job,aliases=[]){
  const previous=jobs.filter(j=>j.key!==job.key&&j.phase==='sent'&&j.persona===job.persona&&j.msg?.from_user_id===job.msg?.from_user_id&&j.msg?.qq?.sender===job.msg?.qq?.sender&&j.at<job.at).at(-1);
  return !!previous&&job.at-previous.at<=180000&&(previous.capability?.kind==='videos'||videoRequested(previous.msg.qq.text,{aliases}));
}
export function drawSubject(text){
  const raw=String(text||'').trim();
  if(/(?:别|不要|不用|不想|不许).{0,4}(?:画|生图)/.test(raw))return null;
  const match=raw.match(/^(?:\/(?:画图|画)|(?:帮我|给我|请你?)?\s*(?:画图|画(?:一?[张幅个只])?|生成(?:一?[张幅])?(?:图|图片)))\s*[:：]?\s*(.+)$/s);
  return match?match[1].trim().slice(0,1200):null;
}
export async function capabilityReply(text,{taskId:ident,scope,call=capability,exclude=[],aliases=[],recentVideo=false}={}){
  const prompt=drawSubject(text);
  if(prompt){
    try{
      const result=await call('draw',{prompt,task_id:ident,scope});
      return {handled:true,text:'画好了，给你看看',capability:{kind:'drawing',files:[{id:ident+'-draw',type:'image',file:result.file}]}};
    }catch{return {handled:true,text:'这次没画出来，绘图服务还没配置好或暂时不可用。',capability:{kind:'drawing',files:[]}};}
  }
  if(videoRequested(text,{aliases})||(recentVideo&&[videoText(text,[],false),videoText(text,aliases)].some(raw=>/^(?:要|好|好啊|好的|可以|发来|发给我|给我推荐|来几个|再来几个|再来点|换几个)$/.test(raw)))){
    try{
      const result=await call('videos',{exclude});
      if(!result.items?.length)return {handled:true,text:'暂时没找到新的热门视频，过会儿再看看。'};
      const lines=result.items.map(v=>`${v.title.slice(0,65)}（${v.author.slice(0,20)}）\n${v.url}`);
      return {handled:true,text:'给你找了这几条B站热门：\n'+lines.join('\n\n'),capability:{kind:'videos',voice:voiceRequested(text),voiceText:'给你找了这几条B站热门，链接发在聊天里了。'+result.items.map(v=>v.title).join('。'),video_ids:result.items.map(v=>v.id),files:[]}};
    }catch{return {handled:true,text:'这会儿热门列表没取到，稍后再试试。'};}
  }
  return {handled:false,voice:voiceRequested(text)};
}

export async function attachVoice(job,{call=capability,allowed=()=>true}={}){
  if(!job.capability?.voice||job.capability.voicePrepared)return;
  // Record failure too: reconnecting must not repeatedly synthesize the same task.
  job.capability.voicePrepared=true;
  try{
    const voice=personaLayers(personaFile(job.persona))?.overrides||{};
    const result=await call('tts',{text:(job.capability.voiceText||job.answer).slice(0,1000),task_id:taskId(job.msg.from_user_id,job.key)+'-voice',...Object.fromEntries(['voice','rate','pitch'].filter(key=>voice[key]).map(key=>[key,voice[key]]))},allowed);
    job.capability.files??=[];job.capability.files.push({id:taskId(job.msg.from_user_id,job.key)+'-voice',type:'record',file:result.file});
  }catch{job.capability.voiceFailed=true;job.answer+='\n（语音暂时没合成好，先用文字回复你。）';}
}

export class InboundAudio{
  constructor({directory,file,bot,config,allowed,roots,onebot,call=capability,notice=()=>{}}){
    Object.assign(this,{directory,file,bot,config,allowed,roots,onebot,call,notice});
    try{this.seen=new Set(JSON.parse(fs.readFileSync(file,'utf8')));}catch{this.seen=new Set();}
  }
  async prepare(event){
    const segments=Array.isArray(event?.message)?event.message:[],records=segments.filter(s=>s?.type==='record');
    if(!records.length)return event;
    const msg=normalizeEvent(event,this.bot),cfg=this.config();
    if(!msg||!this.allowed()||!cfg.enabled||cfg.blockedUsers?.includes(msg.sender)||!cfg[msg.kind==='group'?'groups':'privateUsers']?.includes(msg.peer)||Date.now()-msg.at>180000||msg.at>Date.now()+60000)return null;
    const id=taskId(msg.scope,msg.key);
    if(this.seen.has(id))return null;
    this.seen.add(id);this.seen=new Set([...this.seen].slice(-1000));
    fs.mkdirSync(path.dirname(this.file),{recursive:true});const temp=this.file+'.tmp';fs.writeFileSync(temp,JSON.stringify([...this.seen]));fs.renameSync(temp,this.file);
    const folder=path.join(this.directory,id);fs.mkdirSync(folder,{recursive:true});
    let stage='read';
    try{
      const response=await this.onebot.call('get_record',{file:String(records[0].data?.file||''),out_format:'wav'});
      const dest=path.join(folder,'received.wav');
      if(response.base64!==undefined){
        const encoded=response.base64;
        if(typeof encoded!=='string'||!encoded||encoded.length>28*1024*1024||encoded.length%4||!/^[A-Za-z0-9+/]*={0,2}$/.test(encoded))throw Error('QQ语音数据无效');
        const bytes=Buffer.from(encoded,'base64');if(!bytes.length||bytes.length>20*1024*1024)throw Error('QQ语音数据过大');
        if(bytes.toString('base64')!==encoded)throw Error('QQ语音编码无效');
        fs.writeFileSync(dest,bytes);
      }else{
        const source=fs.realpathSync(response.file||response.file_path||response.path||'');
        if(!this.roots.some(root=>{try{const rel=path.relative(fs.realpathSync(root),source);return rel&&!rel.startsWith('..')&&!path.isAbsolute(rel);}catch{return false;}})||!fs.statSync(source).isFile()||fs.statSync(source).size>20*1024*1024)throw Error('QQ语音不在允许缓存目录');
        fs.copyFileSync(source,dest);
      }
      stage='transcribe';const result=await this.call('asr',{file:dest,task_id:id},this.allowed);
      if(!this.allowed()||!result.text?.trim())return null;
      return {...event,message:[...segments.filter(s=>s.type!=='record'),{type:'text',data:{text:result.text.slice(0,4000)}}],yuyiAudioTranscribed:true};
    }catch{this.notice('capability_unavailable',stage==='read'?'本条语音未能从QQ读取；文字聊天不受影响':'本条语音未能转写，请检查本地语音模型；文字聊天不受影响');return null;}
    finally{fs.rmSync(folder,{recursive:true,force:true});}
  }
}
