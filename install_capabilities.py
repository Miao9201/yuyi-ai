"""Explicit, local-only optional model installation. No chat data is uploaded."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import importlib.util
import urllib.request
import zipfile
from settings import DATA,atomic_write

ROOT=Path(__file__).resolve().parent

def install(*,dependencies=False,asr=False,rag=False):
    state=DATA/'capabilities/install-status.json'
    def report(stage,detail):atomic_write(state,json.dumps({'stage':stage,'detail':detail},ensure_ascii=False).encode())
    if dependencies:
        report('dependencies','正在安装独立的可选能力组件')
        target=ROOT/'runtime/capabilities';target.mkdir(parents=True,exist_ok=True)
        # The portable embedded Python has no pip. Bootstrap the official wheel into
        # an isolated directory; do not install a second system Python or run get-pip.
        pip_dir=ROOT/'runtime/installer-pip'
        if importlib.util.find_spec('pip') is None and not (pip_dir/'pip/__init__.py').is_file():
            request=urllib.request.Request('https://pypi.org/pypi/pip/25.2/json')
            with urllib.request.urlopen(request,timeout=30) as response:metadata=json.load(response)
            wheel=next(f for f in metadata['urls'] if f['filename']=='pip-25.2-py3-none-any.whl')
            if not wheel['url'].startswith('https://files.pythonhosted.org/'):raise ValueError('安装源无效')
            with urllib.request.urlopen(wheel['url'],timeout=60) as response:content=response.read(5000001)
            import hashlib,io
            if len(content)>5000000 or hashlib.sha256(content).hexdigest()!=wheel['digests']['sha256']:raise ValueError('安装组件校验失败')
            pip_dir.mkdir(parents=True,exist_ok=True)
            with zipfile.ZipFile(io.BytesIO(content)) as package:
                for name in package.namelist():
                    if not (pip_dir/name).resolve().is_relative_to(pip_dir.resolve()):raise ValueError('安装组件路径无效')
                package.extractall(pip_dir)
        command=[sys.executable,'-c',"import sys;sys.path.insert(0,sys.argv.pop(1));from pip._internal.cli.main import main;sys.exit(main())",str(pip_dir),'install','--disable-pip-version-check','--no-compile','--target',str(target),'-r',str(ROOT/'requirements-media.txt')]
        with (DATA/'capabilities/install.log').open('w',encoding='utf8') as log:
            result=subprocess.run(command,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:raise ValueError('可选组件安装失败，请查看本机安装日志')
    sys.path.insert(0,str(ROOT/'runtime/capabilities'))
    if asr:
        report('asr','正在下载本地语音模型；不上传语音')
        from huggingface_hub import snapshot_download
        from multimodal_settings import load_config
        name=load_config()['asr']['model'];folder=DATA/'models'/('asr-'+name)
        snapshot_download('Systran/faster-whisper-'+name,local_dir=str(folder),allow_patterns=['model.bin','config.json','tokenizer.json','vocabulary.*','preprocessor_config.json'])
    if rag:
        report('rag','正在下载本地中文向量模型；不上传知识库')
        from fastembed import TextEmbedding
        model=TextEmbedding(model_name='BAAI/bge-small-zh-v1.5',cache_dir=str(DATA/'models/embedding'),threads=2)
        list(model.embed(['本地模型安装检查']))
    report('ready','所选组件和模型已准备好')
    return {'ok':True}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--dependencies',action='store_true');parser.add_argument('--asr',action='store_true');parser.add_argument('--rag',action='store_true');args=parser.parse_args()
    try:print(json.dumps(install(dependencies=args.dependencies,asr=args.asr,rag=args.rag),ensure_ascii=False))
    except Exception:
        atomic_write(DATA/'capabilities/install-status.json',json.dumps({'stage':'error','detail':'组件或模型下载未完成，请检查网络后重试'},ensure_ascii=False).encode())
        print(json.dumps({'ok':False,'error':'组件或模型下载未完成，请检查网络后重试'},ensure_ascii=False));sys.exit(1)
