"""Optional capabilities; credentials never appear in public configuration."""
import copy
import json
import re
import sys
from settings import DATA,atomic_write,protect,validate_base_url

DEFAULTS={
    'voice':{'enabled':True,'provider':'edge','voice':'zh-CN-XiaoyiNeural','rate':'-10%','pitch':'+4Hz','max_chars':300},
    'asr':{'enabled':True,'provider':'local','model':'base','model_path':'','language':'zh','max_seconds':120},
    'drawing':{'enabled':False,'provider':'openai','base_url':'','model':'','size':'1024x1024','max_per_hour':3,'max_per_day':10},
    'videos':{'enabled':True,'count':2,'daily_enabled':False,'daily_time':'12:00','private_users':[],'groups':[]},
}

def load_config():
    file=DATA/'capabilities/config.json'
    raw=json.loads(file.read_text(encoding='utf8')) if file.exists() else {}
    if not isinstance(raw,dict):raise ValueError('能力配置无法读取，请保留原文件后修复')
    return {name:{**values,**raw.get(name,{})} for name,values in copy.deepcopy(DEFAULTS).items()}

def public_config():
    cfg=load_config()
    cfg['drawing']['has_key']=(DATA/'capabilities/drawing-key.dpapi').is_file() or bool(__import__('service_secrets').secret('YUYI_DRAWING_API_KEY'))
    return cfg

def private_config():
    import os
    cfg=load_config();file=DATA/'capabilities/drawing-key.dpapi'
    cfg['drawing_key']=__import__('service_secrets').secret('YUYI_DRAWING_API_KEY') or (protect(file.read_bytes(),True).decode() if file.exists() else '')
    return cfg

def save_config(body):
    if not isinstance(body,dict) or set(body)-set(DEFAULTS)-{'drawing_key'}:raise ValueError('能力配置字段无效')
    cfg=load_config()
    for name,patch in body.items():
        if name=='drawing_key':continue
        if not isinstance(patch,dict) or set(patch)-set(DEFAULTS[name]):raise ValueError('能力配置字段无效')
        cfg[name].update(patch)
    for name,default in DEFAULTS.items():
        for key,original in default.items():
            if type(original) is bool and type(cfg[name][key]) is not bool:raise ValueError('启用状态应为布尔值')
    voice=cfg['voice'];asr=cfg['asr'];draw=cfg['drawing'];video=cfg['videos']
    if voice['provider']!='edge' or asr['provider']!='local' or draw['provider'] not in ('openai','siliconflow'):raise ValueError('不支持的能力提供方')
    if not re.fullmatch(r'[a-z]{2}-[A-Z]{2}-[A-Za-z0-9]+Neural',str(voice['voice'])):raise ValueError('语音音色名称无效')
    for key,unit,maximum in [('rate','%',50),('pitch','Hz',50)]:
        match=re.fullmatch(r'([+-]\d{1,2})'+unit,str(voice[key]))
        if not match or abs(int(match[1]))>maximum:raise ValueError('语速和音高应在-50到+50之间')
    for section,key,low,high in [('voice','max_chars',10,1000),('asr','max_seconds',5,120),('drawing','max_per_hour',1,30),('drawing','max_per_day',1,200),('videos','count',1,5)]:
        value=cfg[section][key]
        if type(value) is not int or not low<=value<=high:raise ValueError('能力参数超出允许范围：'+key)
    if asr['model'] not in ('tiny','base','small') or asr['language'] not in ('zh','ja','en','auto'):raise ValueError('语音识别模型或语言无效')
    for value in (asr['model_path'],draw['model']):
        if not isinstance(value,str) or len(value)>1024 or any(ord(c)<32 for c in value):raise ValueError('模型配置无效')
    if draw['base_url']:draw['base_url']=validate_base_url(draw['base_url'])
    elif draw['enabled']:raise ValueError('请先填写绘图接口地址')
    if draw['enabled'] and not draw['model'].strip():raise ValueError('请先填写绘图模型')
    if draw['size'] not in ('512x512','768x768','1024x1024','1024x1536','1536x1024','auto'):raise ValueError('绘图尺寸无效')
    if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',str(video['daily_time'])):raise ValueError('每日分享时间格式应为HH:MM')
    for key in ('private_users','groups'):
        values=video[key]
        if not isinstance(values,list) or len(values)>200 or any(not isinstance(v,str) or not re.fullmatch(r'[1-9]\d{4,11}',v) for v in values):raise ValueError('分享对象应为QQ号或群号')
        video[key]=list(dict.fromkeys(values))
    if video['daily_enabled']:
        if not video['private_users'] and not video['groups']:raise ValueError('请先选择每日分享对象')
        from qq_settings import load_config as qq_config
        allowed=qq_config()
        if set(video['private_users'])-set(allowed['privateUsers']) or set(video['groups'])-set(allowed['groups']):raise ValueError('分享对象必须在QQ允许列表中')
    key=body.get('drawing_key')
    if key is not None:
        if not isinstance(key,str) or len(key)>8192 or any(ord(c)<32 for c in key):raise ValueError('绘图Key格式无效')
        if key.strip():atomic_write(DATA/'capabilities/drawing-key.dpapi',protect(key.strip().encode()))
    atomic_write(DATA/'capabilities/config.json',json.dumps(cfg,ensure_ascii=False,indent=2).encode())
    return public_config()

if __name__=='__main__':
    try:
        action=sys.argv[1] if len(sys.argv)>1 else ''
        if action=='get':result=public_config()
        elif action=='save':result=save_config(json.loads(sys.stdin.read(65537)))
        elif action=='private':result=private_config()
        else:raise ValueError('能力配置操作无效')
        print(json.dumps(result,ensure_ascii=False))
    except Exception as e:
        print(json.dumps({'error':str(e) if isinstance(e,ValueError) else '能力配置暂时不可用','status':400},ensure_ascii=False));sys.exit(1)
