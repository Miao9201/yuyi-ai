"""Opt-in ordered Markdown persona layers. No permission or credential overrides."""
import hashlib
import json
from pathlib import Path
import re
import sys
import uuid
from settings import ROOT,DATA,atomic_write

BOOLS={'dedupe','toneEnabled','openLoops','proactiveExpression'}
ALLOWED=BOOLS|{'voice','rate','pitch'}

def file_for(name):
    if not isinstance(name,str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}',name):raise ValueError('人设名称无效')
    p=ROOT/'private'/name/'persona.md'
    return p if p.is_file() else ROOT/'upstream-v1.2.0/personas'/(name+'.md')

def read_layers(name):
    base=file_for(name);directory=base.parent/name if base.name!='persona.md' else base.parent/'layers'
    try:
        meta=json.loads((directory/'layers.json').read_text(encoding='utf8'))
        if meta['version']!=1 or not 1<=len(meta['layers'])<=16:return None
        rows=[]
        for r in meta['layers']:
            if not re.fullmatch(r'[0-9a-f]{32}\.md',r['file']):return None
            text=(directory/r['file']).read_text(encoding='utf8')
            if hashlib.sha256(text.encode()).hexdigest()!=r['sha256']:return None
            rows.append({'name':r['name'],'text':text})
        return {'layers':rows,'overrides':validate_overrides(meta.get('overrides',{})),'layered':True,'revision':meta['revision']}
    except (OSError,ValueError,KeyError,TypeError):return None

def validate_overrides(overrides):
    if not isinstance(overrides,dict) or set(overrides)-ALLOWED:raise ValueError('只允许设置表达选项和音色，不能覆盖权限或API')
    for key,value in overrides.items():
        if key in BOOLS and type(value) is not bool:raise ValueError('表达选项无效')
        if key=='voice' and not re.fullmatch(r'[a-z]{2}-[A-Z]{2}-[A-Za-z0-9]+Neural',str(value)):raise ValueError('音色名称无效')
        if key in ('rate','pitch'):
            m=re.fullmatch(r'([+-]\d{1,2})'+('%' if key=='rate' else 'Hz'),str(value))
            if not m or abs(int(m[1]))>50:raise ValueError('音色参数无效')
    return overrides

def load(name):
    current=read_layers(name)
    if current:return current
    file=file_for(name)
    if not file.is_file():raise ValueError('人设不存在')
    return {'layers':[{'name':'原始人设','text':file.read_text(encoding='utf8')}],'overrides':{},'layered':False,'revision':0}

def content(name):return '\n\n'.join(r['text'] for r in load(name)['layers'])

def save(name,rows,overrides):
    base=file_for(name)
    if not base.is_file():raise ValueError('人设不存在')
    if not isinstance(rows,list) or not 1<=len(rows)<=16:raise ValueError('人设可包含1到16个段落')
    if any(not isinstance(r,dict) or set(r)!={'name','text'} or not isinstance(r['name'],str) or not 1<=len(r['name'].strip())<=40 or not isinstance(r['text'],str) or not r['text'].strip() for r in rows):raise ValueError('段落名称和内容不能为空')
    if sum(len(r['text']) for r in rows)>100000:raise ValueError('人设内容过长')
    overrides=validate_overrides(overrides);old=load(name)
    directory=base.parent/name if base.name!='persona.md' else base.parent/'layers'
    if not old['layered']:atomic_write(DATA/'persona-layer-backups'/name/'original.md',base.read_bytes())
    metadata=[]
    for row in rows:
        filename=uuid.uuid4().hex+'.md';text=row['text'];atomic_write(directory/filename,text.encode())
        metadata.append({'file':filename,'name':row['name'].strip(),'sha256':hashlib.sha256(text.encode()).hexdigest()})
    atomic_write(directory/'layers.json',json.dumps({'version':1,'revision':old['revision']+1,'layers':metadata,'overrides':overrides},ensure_ascii=False,indent=2).encode())
    # Old immutable layer files are local recovery artifacts, not additional prompt content.
    return load(name)

def execute(action,body):
    name=body.get('persona','')
    if action=='load':return load(name)
    if action=='save':return save(name,body.get('layers'),body.get('overrides',{}))
    if action=='legacy':
        base=file_for(name);directory=base.parent/name if base.name!='persona.md' else base.parent/'layers'
        (directory/'layers.json').unlink(missing_ok=True);return load(name)
    raise ValueError('未知人设分层操作')

if __name__=='__main__':
    try:print(json.dumps(execute(sys.argv[1],json.loads(sys.stdin.read() or '{}')),ensure_ascii=False))
    except Exception as error:
        print(json.dumps({'error':str(error) if isinstance(error,ValueError) else '人设分层操作失败'},ensure_ascii=False));sys.exit(1)
