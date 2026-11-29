"""Administrator background jobs. No credentials in job files or public status."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
from settings import DATA,ROOT,atomic_write

JOBS=DATA/'capabilities/jobs'

def read_job(file):
    try:return json.loads(file.read_text(encoding='utf8'))
    except (OSError,ValueError):return {}

def alive(pid):
    if not isinstance(pid,int) or pid<=0:return False
    if os.name=='nt':
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.windll.kernel32;kernel.OpenProcess.restype=wintypes.HANDLE
        handle=kernel.OpenProcess(0x1000,False,pid)
        if not handle:return False
        try:
            code=wintypes.DWORD();return bool(kernel.GetExitCodeProcess(handle,ctypes.byref(code))) and code.value==259
        finally:kernel.CloseHandle(handle)
    try:os.kill(pid,0);return True
    except OSError:return False

def jobs():
    result=[]
    for file in sorted(JOBS.glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:50]:
        row=read_job(file)
        if row.get('state') in ('running','queued') and time.time()-row.get('at',0)>10 and not alive(row.get('pid')):
            row.update(state='interrupted',detail='后台任务中断，可重新执行');atomic_write(file,json.dumps(row,ensure_ascii=False).encode())
        if row.get('kind')=='install' and row.get('state')=='running':
            stage=read_job(DATA/'capabilities/install-status.json')
            if stage.get('detail'):row['detail']=stage['detail']
        result.append({k:row[k] for k in ('id','kind','state','detail','at','label','account','persona') if k in row})
    return result

def start(kind,body):
    from account_store import registry_lock
    with registry_lock():return _start(kind,body)

def _start(kind,body):
    if kind not in ('index','install'):raise ValueError('后台任务类型无效')
    payload={};label='本地模型与组件'
    if kind=='index':
        from memory_editor import resolve_scope
        payload={k:body.get(k,'') for k in ('account','persona')};label=resolve_scope(**payload)['label']
    if any(row['state'] in ('queued','running') and row['kind']==kind for row in jobs()):raise ValueError('同类后台任务正在运行，请稍后查看状态')
    ident=uuid.uuid4().hex;file=JOBS/(ident+'.json')
    row={'id':ident,'kind':kind,'state':'queued','detail':'等待处理','at':time.time(),'label':label,**payload}
    atomic_write(file,json.dumps(row,ensure_ascii=False).encode())
    with (JOBS/(ident+'.log')).open('wb') as log:
        child=subprocess.Popen([sys.executable,'-X','utf8',str(ROOT/'capability_admin.py'),'worker',ident],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    return {'job':ident}

def cancelled(ident):return (JOBS/(ident+'.cancel')).exists()

def worker(ident):
    if not __import__('re').fullmatch('[a-f0-9]{32}',ident):raise ValueError('任务标识无效')
    file=JOBS/(ident+'.json');row=read_job(file);row.update(state='running',detail='正在处理',pid=os.getpid(),at=time.time());atomic_write(file,json.dumps(row,ensure_ascii=False).encode())
    try:
        if row['kind']=='install':
            from install_capabilities import install
            install(dependencies=True,asr=True,rag=True)
        else:
            from memory_editor import resolve_scope
            from companion_memory import Knowledge
            from knowledge_api import Library
            scope=resolve_scope(row.get('account',''),row['persona']);scope['file'].parent.mkdir(parents=True,exist_ok=True)
            k=Knowledge(scope['file'])
            try:
                if scope.get('kind'):
                    from qq_moderation import enrich_scope
                    enrich_scope(k,scope)
                latest=[0]
                def progress(done,total):
                    if time.monotonic()-latest[0]<2:return
                    latest[0]=time.monotonic();row.update(at=time.time(),detail=f'记忆向量 {done}/{total}');atomic_write(file,json.dumps(row,ensure_ascii=False).encode())
                k.rebuild_vectors(cancelled=lambda:cancelled(ident),progress=progress)
            finally:k.close()
            if cancelled(ident):raise ValueError('索引任务已取消')
            Library(scope).reindex(cancelled=lambda:cancelled(ident))
        row.update(state='ready',detail='处理完成')
    except Exception as error:
        row.update(state='cancelled' if cancelled(ident) else 'error',detail=str(error)[:160] if isinstance(error,ValueError) else '任务未完成，请检查本地模型或网络后重试')
    row['at']=time.time();atomic_write(file,json.dumps(row,ensure_ascii=False).encode())

def execute(action,body):
    if action=='status':
        from multimodal_service import status
        from rag_store import available
        return {'capabilities':status(),'embedding':{'ready':available(),'provider':'local'},'jobs':jobs(),'wechat_voice':False}
    if action in ('install','index'):return start(action,body)
    if action=='cancel':
        ident=body.get('id','');row=read_job(JOBS/(ident+'.json')) if __import__('re').fullmatch('[a-f0-9]{32}',ident) else {}
        if row.get('kind')!='index' or row.get('state') not in ('queued','running'):raise ValueError('只有正在执行的知识索引可以取消')
        atomic_write(JOBS/(ident+'.cancel'),b'cancel');return {'ok':True}
    if action=='refresh':
        from rag_store import available
        if not available() or any(j['state'] in ('queued','running') for j in jobs()):return {'started':False}
        from memory_editor import scopes
        from knowledge_api import Library
        from memory_editor import resolve_scope
        for scope in scopes()['scopes']:
            if not scope.get('ready'):continue
            key={k:scope[k] for k in ('account','persona')}
            last=max((j.get('at',0) for j in jobs() if j.get('kind')=='index' and all(j.get(k)==v for k,v in key.items())),default=0)
            if time.time()-last<600:continue
            resolved=resolve_scope(**key)
            if not Path(resolved['file']).is_file() and not Library(resolved).sources():continue
            return {'started':True,**start('index',key)}
        return {'started':False}
    raise ValueError('未知能力管理操作')

if __name__=='__main__':
    if len(sys.argv)>2 and sys.argv[1]=='worker':worker(sys.argv[2])
    else:
        try:print(json.dumps(execute(sys.argv[1],json.loads(sys.stdin.read() or '{}')),ensure_ascii=False))
        except Exception as error:
            print(json.dumps({'error':str(error) if isinstance(error,ValueError) else '能力管理暂时不可用'},ensure_ascii=False));sys.exit(1)
