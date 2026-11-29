"""Local vector cache. Source rows and permissions remain authoritative."""
from array import array
from functools import lru_cache
import hashlib
import math
from pathlib import Path
import sqlite3
import sys
from settings import DATA

MODEL='BAAI/bge-small-zh-v1.5'

def available():return any((DATA/'models/embedding').glob('**/*.onnx'))

@lru_cache(maxsize=1)
def _model():
    if not available():raise ValueError('本地中文向量模型尚未就绪')
    sys.path.insert(0,str(Path(__file__).resolve().parent/'runtime/capabilities'))
    from fastembed import TextEmbedding
    return TextEmbedding(model_name=MODEL,cache_dir=str(DATA/'models/embedding'),threads=2,providers=['CPUExecutionProvider'],local_files_only=True)

def encode(texts,query=False):
    model=_model()
    return list(model.query_embed(texts) if query else model.embed(texts,batch_size=24))

def fingerprint(row):return hashlib.sha256((str(row.get('revision',0))+'\n'+row['text']).encode()).hexdigest()

class HybridIndex:
    def __init__(self,database,scope,*,encoder=None,model=MODEL):
        self.owned=not isinstance(database,sqlite3.Connection)
        self.db=sqlite3.connect(database,timeout=15) if self.owned else database
        self.scope=str(scope);self.encoder=encoder or encode;self.model=model
        self.db.execute('CREATE TABLE IF NOT EXISTS rag_vectors(scope TEXT,source_id TEXT,part INTEGER,hash TEXT,model TEXT,dims INTEGER,vector BLOB,PRIMARY KEY(scope,source_id,part))')

    def close(self):
        if self.owned:self.db.close()

    def sync(self,rows,cancelled=lambda:False,progress=lambda done,total:None):
        rows=[r for r in rows if str(r.get('id','')) and str(r.get('text','')).strip()]
        current={str(r['id']):fingerprint(r) for r in rows}
        with self.db:
            for row in self.db.execute('SELECT DISTINCT source_id,hash,model FROM rag_vectors WHERE scope=?',(self.scope,)).fetchall():
                if current.get(row[0])!=row[1] or row[2]!=self.model:self.db.execute('DELETE FROM rag_vectors WHERE scope=? AND source_id=?',(self.scope,row[0]))
        existing={r[0] for r in self.db.execute('SELECT DISTINCT source_id FROM rag_vectors WHERE scope=? AND model=?',(self.scope,self.model))}
        count=0
        for pos,row in enumerate(rows):
            if cancelled():raise ValueError('索引任务已取消')
            progress(pos,len(rows))
            ident=str(row['id'])
            if ident in existing:continue
            text=row['text'][:8000];parts=[text[i:i+480] for i in range(0,len(text),400)]
            vectors=self.encoder(parts,query=False)
            if len(vectors)!=len(parts):raise ValueError('向量模型返回数量异常')
            with self.db:
                for index,v in enumerate(vectors):
                    values=[float(x) for x in v]
                    if not values or not all(math.isfinite(x) for x in values):raise ValueError('向量模型返回内容异常')
                    norm=math.sqrt(sum(x*x for x in values)) or 1
                    blob=array('f',(x/norm for x in values)).tobytes()
                    self.db.execute('INSERT OR REPLACE INTO rag_vectors VALUES(?,?,?,?,?,?,?)',(self.scope,ident,index,current[ident],self.model,len(values),blob))
            count+=1
        return {'indexed':count,'sources':len(rows)}

    def invalidate(self,ident):self.db.execute('DELETE FROM rag_vectors WHERE scope=? AND source_id=?',(self.scope,str(ident)))

    def search(self,query,allowed_ids,limit=3,min_score=.60):
        # A valid ID alone is insufficient: edits invalidate the old content hash immediately.
        current={str(r['id']):fingerprint(r) for r in allowed_ids}
        if not current or not str(query).strip():return []
        cached=[r for r in self.db.execute('SELECT source_id,hash,dims,vector FROM rag_vectors WHERE scope=? AND model=?',(self.scope,self.model)) if current.get(r[0])==r[1]]
        if not cached:return []
        try:q=[float(x) for x in self.encoder([str(query)[:1200]],query=True)[0]]
        except Exception:return []
        norm=math.sqrt(sum(x*x for x in q)) or 1;q=[x/norm for x in q];scores={}
        for ident,_,dims,blob in cached:
            if dims!=len(q) or len(blob)!=dims*4:continue
            vector=array('f');vector.frombytes(blob)
            score=sum(a*b for a,b in zip(q,vector))
            if score>=min_score:scores[ident]=max(score,scores.get(ident,-1))
        return [{'id':ident,'score':score} for ident,score in sorted(scores.items(),key=lambda pair:pair[1],reverse=True)[:limit]]
