"""Reentrant POSIX interprocess locks for service mode; desktop keeps named mutexes."""
from contextlib import contextmanager
import threading
from pathlib import Path

_locks={};_local=threading.local();_guard=threading.Lock()

@contextmanager
def file_lock(file):
    import fcntl
    file=Path(file);key=str(file.resolve())
    with _guard:lock=_locks.setdefault(key,threading.RLock())
    with lock:
        depths=getattr(_local,'depths',{});_local.depths=depths
        if depths.get(key,0):
            depths[key]+=1
            try:yield
            finally:depths[key]-=1
        else:
            file.parent.mkdir(parents=True,exist_ok=True)
            with file.open('a+b') as stream:
                fcntl.flock(stream.fileno(),fcntl.LOCK_EX);depths[key]=1
                try:yield
                finally:depths.pop(key,None);fcntl.flock(stream.fileno(),fcntl.LOCK_UN)
