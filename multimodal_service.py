"""Prepare optional media. Never sends chat messages or reads persona/history files."""
import asyncio
import base64
from contextlib import contextmanager
import hashlib
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlsplit
import wave

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'runtime/capabilities'))
from settings import DATA,atomic_write
import multimodal_settings

MAX_BYTES=20*1024*1024

def task_dir(ident):
    if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',ident):raise ValueError('媒体任务标识无效')
    root=(DATA/'media-tasks').resolve();path=root/ident
    if path.is_symlink() or path.resolve().parent!=root:raise ValueError('媒体任务路径无效')
    path.mkdir(parents=True,exist_ok=True);return path

def ffmpeg():
    for p in [ROOT/'runtime/ffmpeg/ffmpeg.exe',ROOT/'runtime/ffmpeg/bin/ffmpeg.exe',ROOT/'runtime/ffmpeg/ffmpeg']:
        if p.is_file():return str(p)
    found=shutil.which('ffmpeg')
    if found:return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError,RuntimeError):return None

def model_dir():return DATA/'models'/('asr-'+multimodal_settings.load_config()['asr']['model'])

def status():
    cfg=multimodal_settings.public_config();path=cfg['asr']['model_path'] or str(model_dir())
    installed=lambda name:importlib.util.find_spec(name) is not None
    return {'voice':{'ready':installed('edge_tts') and bool(ffmpeg()),'provider':'edge','ffmpeg':bool(ffmpeg())},
            'asr':{'ready':installed('faster_whisper') and (Path(path)/'model.bin').is_file(),'provider':'local','model':cfg['asr']['model']},
            'drawing':{'ready':bool(cfg['drawing']['enabled'] and cfg['drawing']['has_key'] and cfg['drawing']['model'] and cfg['drawing']['base_url'])},
            'videos':{'ready':cfg['videos']['enabled']}}

def _url_allowed(raw,local_origin=''):
    url=urlsplit(raw)
    if url.username or url.password or url.scheme not in ('https','http') or not url.hostname:raise ValueError('媒体地址无效')
    base=urlsplit(local_origin)
    if url.scheme=='http' and not(url.hostname in ('127.0.0.1','localhost','::1') and (url.scheme,url.netloc)==(base.scheme,base.netloc)):raise ValueError('媒体地址必须使用HTTPS')
    for result in socket.getaddrinfo(url.hostname,url.port or (443 if url.scheme=='https' else 80),type=socket.SOCK_STREAM):
        ip=ipaddress.ip_address(result[4][0])
        proxy_dns=url.scheme=='https' and ip.version==4 and ip in ipaddress.ip_network('198.18.0.0/15') and (url.hostname=='api.bilibili.com' or (url.scheme,url.netloc)==(base.scheme,base.netloc))
        if not ip.is_global and not proxy_dns and not(ip.is_loopback and (url.scheme,url.netloc)==(base.scheme,base.netloc)):raise ValueError('不能读取内网媒体地址')
    return raw

def download(url,*,limit=MAX_BYTES,local_origin='',headers=None,body=None,timeout=45):
    _url_allowed(url,local_origin)
    class Redirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            _url_allowed(newurl,local_origin)
            if body is not None:raise ValueError('接口请求不允许重定向')
            return super().redirect_request(req,fp,code,msg,headers,newurl)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),Redirect())
    request=urllib.request.Request(url,data=body,headers=headers or {})
    with opener.open(request,timeout=timeout) as response:
        if int(response.headers.get('content-length') or 0)>limit:raise ValueError('媒体或接口返回过大')
        data=response.read(limit+1)
        if len(data)>limit:raise ValueError('媒体或接口返回过大')
        return data

def json_request(url,*,body=None,key='',local_origin='',timeout=45,headers=None):
    headers={**(headers or {}),'Accept':'application/json'}
    if body is not None:headers['Content-Type']='application/json'
    if key:headers['Authorization']='Bearer '+key
    return json.loads(download(url,limit=MAX_BYTES,body=json.dumps(body).encode() if body is not None else None,headers=headers,local_origin=local_origin,timeout=timeout))

def tts(text,task_id,voice=None,rate=None,pitch=None):
    cfg=multimodal_settings.load_config()['voice']
    if not cfg['enabled']:raise ValueError('语音输出未启用')
    if not isinstance(text,str) or not text.strip() or len(text)>1000:raise ValueError('朗读内容为空或过长')
    text=text.strip()[:cfg['max_chars']]
    if not status()['voice']['ready']:raise ValueError('语音组件或FFmpeg尚未安装')
    voice=voice or cfg['voice'];rate=rate or cfg['rate'];pitch=pitch or cfg['pitch']
    for value,unit in [(rate,'%'),(pitch,'Hz')]:
        m=re.fullmatch(r'([+-]\d{1,2})'+unit,str(value))
        if not m or abs(int(m[1]))>50:raise ValueError('语音参数无效')
    if not re.fullmatch(r'[a-z]{2}-[A-Z]{2}-[A-Za-z0-9]+Neural',voice):raise ValueError('音色名称无效')
    import edge_tts
    folder=task_dir(task_id);mp3=folder/'voice.mp3';wav=folder/'voice.wav'
    async def synth():
        await asyncio.wait_for(edge_tts.Communicate(text.strip(),voice,rate=rate,pitch=pitch).save(str(mp3)),timeout=45)
    asyncio.run(synth())
    result=subprocess.run([ffmpeg(),'-nostdin','-v','error','-y','-i',str(mp3),'-ar','48000','-ac','1','-c:a','pcm_s16le',str(wav)],stdin=subprocess.DEVNULL,capture_output=True,timeout=45,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode or not wav.is_file():raise ValueError('语音转码失败，本次只保留文字回复')
    with wave.open(str(wav)) as audio:
        if audio.getnchannels()!=1 or audio.getframerate()!=48000 or not 0<audio.getnframes()/audio.getframerate()<=120:raise ValueError('合成语音格式异常')
    mp3.unlink(missing_ok=True)
    return {'ok':True,'file':str(wav),'mime':'audio/wav','provider':'edge'}

def asr(file,task_id):
    cfg=multimodal_settings.load_config()['asr'];folder=task_dir(task_id)
    source=Path(file).resolve();root=(DATA/'media-tasks').resolve()
    if not source.is_relative_to(root) or not source.is_file() or source.stat().st_size>MAX_BYTES:raise ValueError('语音文件不在允许的任务缓存中')
    if not cfg['enabled'] or not status()['asr']['ready']:raise ValueError('本地语音模型尚未就绪')
    if not ffmpeg():raise ValueError('FFmpeg尚未安装')
    wav=folder/'input.wav'
    try:
        result=subprocess.run([ffmpeg(),'-nostdin','-v','error','-y','-i',str(source),'-t',str(cfg['max_seconds']+1),'-ar','16000','-ac','1','-c:a','pcm_s16le',str(wav)],stdin=subprocess.DEVNULL,capture_output=True,timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:raise ValueError('语音格式无法识别')
        with wave.open(str(wav)) as audio:
            if audio.getnframes()/audio.getframerate()>cfg['max_seconds']:raise ValueError('语音超过时长上限')
        from faster_whisper import WhisperModel
        import numpy as np
        with wave.open(str(wav)) as audio:samples=np.frombuffer(audio.readframes(audio.getnframes()),dtype=np.int16).astype(np.float32)/32768.0
        model=WhisperModel(cfg['model_path'] or str(model_dir()),device='cpu',compute_type='int8',local_files_only=True,cpu_threads=2,num_workers=1)
        segments,_=model.transcribe(samples,language=None if cfg['language']=='auto' else cfg['language'],beam_size=2,vad_filter=True)
        text=''.join(s.text for s in segments).strip()[:4000]
        if not text:raise ValueError('未识别到清晰语音')
        return {'ok':True,'text':text,'provider':'local'}
    finally:
        wav.unlink(missing_ok=True)
        if source.parent==folder:source.unlink(missing_ok=True)

@contextmanager
def _budget_lock():
    folder=DATA/'capabilities';folder.mkdir(parents=True,exist_ok=True);lock=folder/'drawing-budget.lock';deadline=time.monotonic()+2
    while True:
        try:fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY);break
        except FileExistsError:
            if lock.stat().st_mtime<time.time()-300:lock.unlink(missing_ok=True);continue
            if time.monotonic()>deadline:raise ValueError('绘图任务忙，请稍后重试')
            time.sleep(.05)
    try:yield
    finally:os.close(fd);lock.unlink(missing_ok=True)

def draw(prompt,task_id,scope):
    cfg=multimodal_settings.private_config();drawing=cfg['drawing']
    if not drawing['enabled'] or not cfg['drawing_key'] or not drawing['base_url'] or not drawing['model']:raise ValueError('请先配置绘图接口和独立Key')
    if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=1200 or re.search(r'\b(?:sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9]{20,})',prompt):raise ValueError('画面描述为空、过长或包含密钥')
    folder=task_dir(task_id);file=folder/'generated-image';now=time.strftime('%Y-%m-%d:%H');day=now[:10]
    marker=folder/'drawing-state.json';digest=hashlib.sha256(json.dumps([scope,prompt,drawing['provider'],drawing['model'],drawing['size']],ensure_ascii=False).encode()).hexdigest()
    with _budget_lock():
        if marker.exists():
            previous=json.loads(marker.read_text())
            if previous.get('hash')==digest and previous.get('state')=='ready':
                cached=folder/previous.get('name','')
                if cached.is_file() and cached.parent==folder:return {'ok':True,'file':str(cached),'provider':drawing['provider']}
            raise ValueError('这次绘图调用已提交，状态未确认，不自动重复计费')
        path=DATA/'capabilities/drawing-budget.json'
        try:budget=json.loads(path.read_text())
        except (OSError,ValueError):budget={}
        if budget.get('hour')!=now:budget.update(hour=now,hour_count=0)
        if budget.get('day')!=day:budget.update(day=day,day_count=0)
        if budget.get('hour_count',0)>=drawing['max_per_hour'] or budget.get('day_count',0)>=drawing['max_per_day']:raise ValueError('已达到绘图调用上限')
        budget.update(hour_count=budget.get('hour_count',0)+1,day_count=budget.get('day_count',0)+1)
        atomic_write(path,json.dumps(budget).encode())
        atomic_write(marker,json.dumps({'state':'submitted','hash':digest}).encode())
    body={'model':drawing['model'],'prompt':prompt.strip(),'n':1,('image_size' if drawing['provider']=='siliconflow' else 'size'):drawing['size']}
    base=drawing['base_url'].rstrip('/');url=base+('/images/generations' if base.endswith('/v1') else '/v1/images/generations')
    response=json_request(url,body=body,key=cfg['drawing_key'],local_origin=base,timeout=120)
    items=response.get('data') or response.get('images') or []
    if not items or not isinstance(items[0],dict):raise ValueError('绘图接口没有返回图片')
    first=items[0]
    if first.get('b64_json'):
        try:data=base64.b64decode(first['b64_json'],validate=True)
        except (ValueError,TypeError):raise ValueError('绘图返回格式异常') from None
    elif first.get('url'):data=download(first['url'],limit=MAX_BYTES,local_origin=base)
    else:raise ValueError('绘图返回格式不支持')
    if len(data)>MAX_BYTES:raise ValueError('生成图片过大')
    ext='.png' if data.startswith(b'\x89PNG\r\n\x1a\n') else '.jpg' if data.startswith(b'\xff\xd8\xff') else ''
    if not ext:raise ValueError('生成内容不是支持的图片')
    import io
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.width*image.height>40000000:raise ValueError('生成图片尺寸过大')
            image.load()
    except OSError:raise ValueError('生成图片无法解码') from None
    file=file.with_suffix(ext);atomic_write(file,data)
    atomic_write(marker,json.dumps({'state':'ready','hash':digest,'name':file.name}).encode())
    return {'ok':True,'file':str(file),'provider':drawing['provider']}

def videos(count=None,exclude=None):
    count=multimodal_settings.load_config()['videos']['count'] if count is None else count
    if type(count) is not int or not 1<=count<=5:raise ValueError('推荐数量应为1到5条')
    cfg=multimodal_settings.load_config()['videos']
    if not cfg['enabled']:raise ValueError('热门推荐未启用')
    raw=json_request('https://api.bilibili.com/x/web-interface/popular?ps=30&pn=1',headers={'User-Agent':'Mozilla/5.0','Referer':'https://www.bilibili.com/'})
    if raw.get('code')!=0:raise ValueError('热门来源暂时不可用')
    items=[];seen=set(exclude or [])
    for v in (raw.get('data') or {}).get('list',[]):
        ident=v.get('bvid','')
        if not re.fullmatch(r'BV[A-Za-z0-9]{10}',ident) or ident in seen:continue
        clean=lambda t,n:re.sub(r'[\x00-\x1f]',' ',str(t or ''))[:n]
        items.append({'id':ident,'title':clean(v.get('title'),120),'author':clean((v.get('owner') or {}).get('name'),60),'description':clean(v.get('desc'),180),'url':'https://www.bilibili.com/video/'+ident})
        seen.add(ident)
        if len(items)>=count:break
    return {'ok':True,'items':items,'source':'bilibili-popular','fetched_at':time.time()}

def execute(action,body):
    fields={'status':set(),'tts':{'text','task_id','voice','rate','pitch'},'asr':{'file','task_id'},'draw':{'prompt','task_id','scope'},'videos':{'count','exclude'}}
    if action not in fields or not isinstance(body,dict) or set(body)-fields[action]:raise ValueError('能力请求字段无效')
    return {'status':status,'tts':tts,'asr':asr,'draw':draw,'videos':videos}[action](**body)

if __name__=='__main__':
    try:print(json.dumps(execute(sys.argv[1],json.loads(sys.stdin.read(65537) or '{}')),ensure_ascii=False))
    except Exception as e:
        message=str(e) if isinstance(e,ValueError) else '能力服务暂时不可用，请检查网络和组件状态'
        print(json.dumps({'ok':False,'error':message[:200],'status':400},ensure_ascii=False));sys.exit(1)
