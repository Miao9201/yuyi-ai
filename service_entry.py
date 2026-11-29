"""Own headless service supervisor. Reuses platform engines, scope and confirmed queues."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from settings import ROOT,DATA,atomic_write,load_config,load_key
from runtime_paths import node_executable

def initialize():
    if os.environ.get('YUYI_SERVICE')!='1':raise ValueError('请显式设置 YUYI_SERVICE=1 后运行服务入口')
    from service_secrets import secret
    project=ROOT/'upstream-v1.2.0';(project/'data').mkdir(parents=True,exist_ok=True)
    defaults={'enabled':False,'transport':'ilink','model':'deepseek-chat','api_base_url':'https://api.deepseek.com','poll_seconds':2.5,'contact':'用户'}
    if not (DATA/'config.json').exists():atomic_write(DATA/'config.json',json.dumps(defaults,ensure_ascii=False).encode())
    if not (project/'data/config.json').exists():
        atomic_write(project/'data/config.json',json.dumps({'desktopAdapterEnabled':True,'defaultPersona':'linmuwan','chatModel':'deepseek-chat','chatBaseUrl':'https://api.deepseek.com','visionModelDeepseek':'deepseek-chat','visionEnabled':True}).encode())
    from qq_settings import load_config as qq_config,save_config as save_qq
    if not (DATA/'qq/settings.json').exists():save_qq({})
    for name in ('YUYI_CHAT_API_KEY','YUYI_DRAWING_API_KEY','YUYI_ONEBOT_TOKEN','YUYI_NAPCAT_WEBUI_TOKEN'):secret(name)
    return project

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--check',action='store_true');args=parser.parse_args()
    project=initialize()
    if args.check:print(json.dumps({'ok':True,'mode':'service','private_data_migrated':False}));return
    from capability_admin import alive
    from ilink_bot import WorkerPool,stop_child
    from account_store import account_dir,consume_connect_request
    from qq_bot import QQWorker,spawn_worker,error_state
    import qq_settings
    marker=DATA/'service.json'
    (DATA/'service-stop').unlink(missing_ok=True)
    if marker.exists() and alive(json.loads(marker.read_text()).get('pid')):raise ValueError('服务已经运行')
    atomic_write(marker,json.dumps({'pid':os.getpid()}).encode());atomic_write(project/'data/bridge.pid',str(os.getpid()).encode())
    env={**os.environ,'WX_DESKTOP_PYTHON':sys.executable};console=None;pool=None;qq=None;stopping=False
    def quit_service(*_):
        nonlocal stopping
        stopping=True
    signal.signal(signal.SIGTERM,quit_service);signal.signal(signal.SIGINT,quit_service)
    def status(ident):
        try:return json.loads((account_dir(ident)/'status.json').read_text(encoding='utf8'))
        except (OSError,ValueError):return {}
    def spawn(ident,revision):
        folder=account_dir(ident);folder.mkdir(parents=True,exist_ok=True)
        child_env={**env,'DEEPSEEK_API_KEY':load_key(),'WX_COMPANION_RUN_ID':load_config().get('run_id',''),'WX_ILINK_ACCOUNT_ID':ident,'WX_ILINK_ACCOUNT_REVISION':revision}
        log=folder/'run.log' if ident else project/'data/run.log'
        with log.open('a',encoding='utf8') as output:return subprocess.Popen([node_executable(),str(project/'ilink-runtime.mjs')],cwd=project,env=child_env,stdin=subprocess.DEVNULL,stdout=output,stderr=output)
    try:
        console=subprocess.Popen([node_executable(),str(project/'console/server.mjs')],cwd=project,env=env,stdin=subprocess.DEVNULL)
        active_run=None;pool=WorkerPool(spawn,status);qq=QQWorker(lambda:spawn_worker({**env,'DEEPSEEK_API_KEY':load_key(),'WX_COMPANION_RUN_ID':load_config().get('run_id','')}),error_state)
        while not stopping and not (DATA/'service-stop').exists():
            if console.poll() is not None:raise ValueError('控制台意外退出')
            cfg=load_config();enabled=bool(cfg.get('enabled')) and not (DATA/'stop').exists()
            if active_run!=cfg.get('run_id'):
                pool.close();qq.close();active_run=cfg.get('run_id')
            platforms=qq_settings.load_config()
            if consume_connect_request():pool.reconnect()
            pool.reconcile(primary_enabled=enabled and platforms['wechatEnabled'])
            qq.reconcile(enabled and platforms['enabled'])
            time.sleep(.5)
    finally:
        if qq:qq.close()
        if pool:pool.close()
        if console:stop_child(console)
        marker.unlink(missing_ok=True);(project/'data/bridge.pid').unlink(missing_ok=True)

if __name__=='__main__':
    try:main()
    except Exception as error:
        print(str(error) if isinstance(error,ValueError) else '服务启动失败，请检查依赖和持久目录权限',file=sys.stderr);sys.exit(1)
