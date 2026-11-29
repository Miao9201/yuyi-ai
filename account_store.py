"""The local user's WeChat credential boundary; never expose decrypted auth."""
from contextlib import contextmanager
import ctypes
import hashlib
import json
import os
import sys
import time
from settings import DATA, protect, load_config


@contextmanager
def registry_lock():
    if os.name!='nt':
        from platform_utils import file_lock
        with file_lock(DATA/'locks/accounts.lock'):yield
        return
    kernel=ctypes.windll.kernel32
    kernel.CreateMutexW.restype=ctypes.c_void_p
    name='Local\\ChatBotAccounts_'+hashlib.sha256(str(DATA.resolve()).encode()).hexdigest()[:16]
    handle=kernel.CreateMutexW(None,False,name)
    if not handle:raise OSError('无法锁定账号资料')
    try:
        result=kernel.WaitForSingleObject(ctypes.c_void_p(handle),10000)
        if result not in (0,128):raise OSError('账号资料正忙，请稍后重试')
        try:yield
        finally:kernel.ReleaseMutex(ctypes.c_void_p(handle))
    finally:kernel.CloseHandle(ctypes.c_void_p(handle))


def account_dir(ident=''):
    if ident:raise ValueError('微信仅支持本机用户自己的账号')
    return DATA


def assert_current_worker(ident):
    account_dir(ident)


def load_credential(ident=''):
    file=account_dir(ident)/'ilink-auth.dpapi'
    return json.loads(protect(file.read_bytes(),True).decode('utf8')) if file.exists() else None


def public_identity(ident=''):
    cred=load_credential(ident)
    if not cred or not cred.get('userId'):return {'bound':False,'name':'未绑定微信','source':'none'}
    for key in ('nickname','displayName'):
        name=cred.get(key)
        if isinstance(name,str) and name.strip() and len(name)<=80 and not any(ord(c)<32 for c in name):
            return {'bound':True,'name':name.strip(),'source':'nickname'}
    return {'bound':True,'name':cred['userId'],'source':'identifier'}


def save_credential(ident,data):
    if not isinstance(data,dict) or not all(isinstance(data.get(k),str) and data[k] for k in ('token','baseUrl','accountId','userId')):raise ValueError('授权资料不完整')
    with registry_lock():
        folder=account_dir(ident)
        folder.mkdir(parents=True,exist_ok=True)
        file=folder/'ilink-auth.dpapi';tmp=file.with_suffix('.tmp')
        tmp.write_bytes(protect(json.dumps(data).encode('utf8')));tmp.replace(file)


def guard_persona(persona):
    assert_current_worker(os.environ.get('WX_ILINK_ACCOUNT_ID',''))
    return persona


def account_status(ident=''):
    account_dir(ident)
    try:status=json.loads((account_dir(ident)/'status.json').read_text(encoding='utf8'))
    except (OSError,ValueError):status={'state':'starting','detail':'等待启动连接'}
    cfg=load_config()
    if not cfg.get('enabled'):return {'state':'stopped','detail':'全局回复已停止'}
    allowed=('state','detail','at','qr','qrVersion','expiresAt','accountRevision','runId')
    return {k:status[k] for k in allowed if k in status}


def qr_available(ident=''):
    s=account_status(ident)
    return s.get('state')=='awaiting_scan' and s.get('qr') is True and s.get('expiresAt',0)>time.time()*1000 and (account_dir(ident)/'ilink-qr.png').is_file()


def public_accounts():
    cfg_file=DATA.parent/'upstream-v1.2.0/data/config.json'
    try:persona=json.loads(cfg_file.read_text(encoding='utf8')).get('defaultPersona','linmuwan')
    except (OSError,ValueError):persona='linmuwan'
    identity=public_identity()
    label=identity['name'] if identity['source']=='nickname' else '我的微信'
    return {'accounts':[{'id':'','label':label,'persona':persona,'enabled':bool(load_config().get('enabled')),'primary':True,'status':account_status()}]}


def request_connect():
    with registry_lock():
        status=account_status()
        if load_credential() and status.get('state') in ('listening','generating','sending','api_error'):
            return {'connected':True}
        if qr_available():return {'waiting':True}
        if status.get('state') in ('auth_expired','auth_conflict','needs_verification'):
            (DATA/'ilink-auth.dpapi').unlink(missing_ok=True)
        DATA.mkdir(parents=True,exist_ok=True)
        (DATA/'ilink-reconnect').write_text('connect',encoding='ascii')
        return {'waiting':True}


def consume_connect_request():
    with registry_lock():
        marker=DATA/'ilink-reconnect'
        if not marker.exists():return False
        marker.unlink();return True


def main():
    action=sys.argv[1];body=json.loads(sys.stdin.read() or '{}')
    if action=='list':result=public_accounts()
    elif action=='identity':result=public_identity()
    elif action=='connect':result=request_connect()
    else:raise ValueError('未知操作')
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(json.dumps({'error':str(exc) if isinstance(exc,ValueError) else '账号资料操作失败'},ensure_ascii=False));sys.exit(1)
