"""Create new server secrets interactively; never import desktop credentials."""
import getpass
import os
from pathlib import Path
import secrets

root=Path(__file__).resolve().parent;folder=root/'secrets';folder.mkdir(exist_ok=True)
os.chmod(folder,0o700)
def create(file,value):
    if file.exists():return
    descriptor=os.open(file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(descriptor,'w',encoding='utf8') as stream:stream.write(value+'\n')
if not (folder/'chat-key.txt').exists():
    key=getpass.getpass('输入聊天模型 API Key（不会显示）：').strip()
    if not key:raise SystemExit('未提供密钥，未创建部署配置')
    create(folder/'chat-key.txt',key)
create(folder/'onebot-token.txt',secrets.token_urlsafe(32));create(folder/'napcat-token.txt',secrets.token_urlsafe(32))
create(root/'.env','NAPCAT_WEBUI_TOKEN='+ (folder/'napcat-token.txt').read_text().strip())
print('服务端密钥文件已就绪。请勿上传 cloud/secrets 或 cloud/.env。')
