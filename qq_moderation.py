"""Local text filtering and reversible suppression of a blocked QQ member's memories."""
import hashlib
import json
import re
import unicodedata
import qq_settings as qq
from settings import ROOT

RULES=json.loads((ROOT/'upstream-v1.2.0/src/qq-moderation-rules.json').read_text(encoding='utf8'))


def normalize(value):
    return ''.join(c for c in unicodedata.normalize('NFKC',str(value or '')).lower() if not c.isspace() and unicodedata.category(c)[0] not in ('P','S') and unicodedata.category(c)!='Cf')


def moderation_reason(sender,text,cfg):
    if str(sender) in cfg.get('blockedUsers',[]):return 'blocked_user'
    if cfg.get('filterUnfriendly') is False:return ''
    content=normalize(text)
    if any(normalize(term) in content for term in RULES['terms']) or any(re.search(pattern,content) for pattern in RULES['patterns']):return 'unfriendly'
    if any(normalize(term) and normalize(term) in content for term in cfg.get('blockedTerms',[])):return 'blocked_term'
    return ''


def queue_senders(data,persona):
    owner=data.get('owner','');parts=owner.split(':')
    if len(parts)!=4 or parts[0]!='qq' or parts[2] not in ('group','private'):return {}
    try:qq.account(parts[1]);qq.account(parts[3])
    except ValueError:return {}
    result={}
    for job in data.get('jobs',[]):
        msg=job.get('msg',{}).get('qq',{})
        if job.get('persona')!=persona or msg.get('scope')!=owner or msg.get('bot')!=parts[1] or msg.get('kind')!=parts[2] or msg.get('peer')!=parts[3]:continue
        try:sender=qq.account(msg.get('sender'))
        except ValueError:continue
        result[str(job.get('key'))]=(sender,str(msg.get('senderName',''))[:60])
    return result


def backfill_senders(knowledge,sources):
    for row in knowledge.db.execute("SELECT id,source_ids FROM memories WHERE origin='live' AND sender_id=''").fetchall():
        found={sources[str(key)] for key in json.loads(row['source_ids']) if str(key) in sources}
        if len(found)==1:
            sender,name=found.pop();knowledge.db.execute('UPDATE memories SET sender_id=?,sender_name=? WHERE id=?',(sender,name,row['id']))
    knowledge.db.commit()


def enrich_scope(knowledge,scope):
    if not scope.get('owner','').startswith('qq:'):return
    file=qq.DATA/'qq/queues'/(hashlib.sha256(scope['owner'].encode()).hexdigest()[:32]+'.json')
    try:data=json.loads(file.read_text(encoding='utf8'))
    except (OSError,ValueError):return
    if data.get('owner')==scope['owner']:backfill_senders(knowledge,queue_senders(data,scope['persona']))


def block_user(sender,purge=True):
    from companion_memory import Knowledge
    sender=qq.account(sender)
    if type(purge) is not bool:raise ValueError('停用旧记忆选项无效')
    cfg=qq.load_config();qq.save_config({'blockedUsers':list(dict.fromkeys([*cfg['blockedUsers'],sender]))})
    if not purge:return 0
    sources={};owners={}
    for file in (qq.DATA/'qq/queues').glob('*.json'):
        data=json.loads(file.read_text(encoding='utf8'))
        for persona in {job.get('persona','') for job in data.get('jobs',[])}:
            if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}',persona):continue
            name=hashlib.sha256((data.get('owner','')+'::'+persona).encode()).hexdigest()[:32]+'.sqlite3'
            sources[name]=queue_senders(data,persona);owners[name]=data.get('owner','')+'::'+persona
    count=0;affected=set()
    for file in (qq.DATA/'qq/memories').glob('*.sqlite3'):
        knowledge=Knowledge(file)
        try:
            backfill_senders(knowledge,sources.get(file.name,{}))
            rows=knowledge.db.execute("SELECT id,revision FROM memories WHERE origin='live' AND sender_id=? AND deleted=0",(sender,)).fetchall()
            for row in rows:knowledge.editor_change('memories',row['id'],row['revision'],{'deleted':True});count+=1
            if rows and file.name in owners:affected.add(owners[file.name])
        finally:knowledge.close()
    # Derived summaries have no sender provenance; rebuild them from allowed turns.
    if affected:
        from settings import atomic_write
        topics=qq.DATA/'qq/runtime/topics.json'
        try:store=json.loads(topics.read_text(encoding='utf8'))
        except (OSError,ValueError):store={}
        for uid in affected:
            store.pop(uid,None)
            digest=hashlib.sha1(uid.encode()).hexdigest()[:16]
            for folder,content in [('memory',b'[]'),('scenes',b'null')]:
                file=qq.DATA/'qq/runtime'/folder/(digest+'.json')
                if file.exists():atomic_write(file,content)
        if topics.exists():atomic_write(topics,json.dumps(store,ensure_ascii=False).encode('utf8'))
    return count
