"""Derived reminders from currently active, confirmed rows; no independent private cache."""
import re

def open_loops(knowledge,allowed=lambda row:True):
    rows=[dict(r) for r in knowledge.db.execute("SELECT * FROM memories WHERE origin='live' AND deleted=0 ORDER BY at DESC LIMIT 30")]
    usable=knowledge._usable(rows,'memories');result=[];later=''
    for row in usable:
        if not allowed(row):continue
        user=row['text'].split('\nAI：')[0]
        if re.search(r'明天|待会|等会|一会|下次|回头|周末',user) and not re.search(r'算了|取消|不用了|完成了|已经.*(?:好了|做了)',user) and not re.search(r'算了|取消|完成了',later):
            result.append({'source_ids':row['source_ids'],'text':user[:180],'at':row['at']})
        later+=user[:300]
        if len(result)>=3:break
    return result

def reference(knowledge,persona,allowed=lambda row:True):
    from persona_layers import load
    try:enabled=load(persona)['overrides'].get('openLoops',False)
    except ValueError:return ''
    if not enabled:return ''
    rows=open_loops(knowledge,allowed)
    return ('【对方近期提过的待办，仅供本轮相关时接话，不代表已经完成，不主动催促】\n'+'\n'.join(r['at'][:16]+' '+r['text'] for r in rows)) if rows else ''
