"""Explicit server-mode secrets. Desktop credentials keep Windows DPAPI."""
import os
from pathlib import Path

def service_mode():return os.environ.get('YUYI_SERVICE')=='1'

def secret(name):
    value=os.environ.get(name,'')
    if not value and os.environ.get(name+'_FILE'):
        file=Path(os.environ[name+'_FILE'])
        if not file.is_file() or file.stat().st_size>8192:raise ValueError('服务端 Secret 文件缺失或过大')
        value=file.read_text(encoding='utf8').strip()
    if len(value)>8192 or any(ord(c)<32 for c in value):raise ValueError('服务端 Secret 格式无效')
    return value

def crypt(data,decrypt=False):
    if not service_mode():raise ValueError('此平台需使用显式服务模式，不能读取Windows密钥')
    from cryptography.fernet import Fernet,InvalidToken
    from settings import DATA
    explicit=secret('YUYI_MASTER_KEY')
    if explicit:key=explicit.encode()
    else:
        file=DATA/'.service-master.key'
        try:
            fd=os.open(file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        except FileExistsError:pass
        else:
            with os.fdopen(fd,'wb') as stream:stream.write(Fernet.generate_key())
        key=file.read_bytes()
    try:return Fernet(key).decrypt(data) if decrypt else Fernet(key).encrypt(data)
    except (InvalidToken,ValueError):raise ValueError('服务端凭据无法解密，请保留原主密钥或重新扫码') from None
