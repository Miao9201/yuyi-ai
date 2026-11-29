import json
from pathlib import Path
import tempfile
import unittest
from PIL import Image
from companion_memory import Knowledge,clean_messages,collect_media,reply_turn_stats

TARGET='private-target';SELF='self-user'
def msg(i,text,role=TARGET,at='2025-06-01T12:00:00+08:00',kind='text',category='text',**extra):
    return {'id':str(i),'text':text,'sender_id':role,'sent_at':at,'kind':kind,'category':category,**extra}


class CompanionMemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.k=Knowledge(self.root/'memory.sqlite3')
    def tearDown(self):self.k.close();self.tmp.cleanup()
    def test_quote_and_voice_roles_are_not_confused_and_flagged_audio_is_excluded(self):
        rows=clean_messages([msg('a','我爱奶茶',SELF),msg('b','',kind='xml',category='quote',display_text='你又喝奶茶\n引用：用户：我爱奶茶'),msg('c','我在画画',kind='voice',category='voice',transcription={'human_verified':False}),msg('d','可能识错',kind='voice',category='voice',transcription={'needs_review':True}),msg('e','你撤回了一条消息',category='system')])
        self.assertEqual([r['text'] for r in rows],['我爱奶茶','你又喝奶茶','我在画画'])
        self.assertEqual(rows[1]['role'],'私密角色');self.assertTrue(rows[2]['machine_transcript'])
    def test_memories_keep_dates_speakers_and_source_ids(self):
        rows=clean_messages([msg('a','你最近怎么熬夜了',SELF),msg('b','今晚保底画到4点')])
        self.k.import_records(rows)
        found=self.k.search('以前是不是经常熬夜画画')
        self.assertTrue(found);self.assertIn('2025-06-01',found[0]['at']);self.assertIn('私密角色：今晚保底画到4点',found[0]['text']);self.assertIn('b',found[0]['source_ids'])
    def test_recent_style_is_prioritized_and_only_target_replies_are_examples(self):
        rows=clean_messages([msg('a','最近怎么样',SELF,at='2023-01-01T12:00:00+08:00'),msg('b','老版本回答',at='2023-01-01T12:01:00+08:00'),msg('c','最近怎么样',SELF),msg('d','最近在画画')])
        self.k.import_records(rows);found=self.k.examples('最近怎么样')
        self.assertEqual(found[0]['answer'],'最近在画画');self.assertNotIn('最近怎么样',[x['answer'] for x in found])
    def test_reply_turn_counts_all_text_bubbles_until_the_next_user_message(self):
        messages=[msg('before','不计入'),msg('first','你说',SELF)]
        messages.extend(msg(f'reply-{i}','好啊') for i in range(7))
        messages.extend([msg('voice','语音转写不计',kind='voice',category='voice'),
                         msg('separator','',SELF,kind='image',category='image'),
                         msg('last','还没等到下次发言')])
        rows=clean_messages(messages)
        style=reply_turn_stats(messages,rows,TARGET,SELF,2025)
        self.assertEqual(style,{'samples':1,'typical_counts':[7],'middle_chars':[14,14]})
        self.k.import_records(rows,reply_turns=style)
        prompt=self.k.reference('你说')
        self.assertIn('整轮常见 7 条',prompt)
        self.assertIn('整轮合计 14 字',prompt)
        self.assertNotIn('单条文字中位数',prompt)

    def test_unrelated_or_instruction_like_query_does_not_invent_a_memory(self):
        self.k.import_records(clean_messages([msg('a','周末要画画')]))
        self.assertEqual(self.k.search('航空发动机叶片制造'),[])
        self.k.search('"; DROP TABLE memories;--');self.assertTrue(self.k.search('画画'))
    def test_partial_metaphor_match_does_not_become_an_unrelated_technical_memory(self):
        self.k.import_records(clean_messages([msg('a','我就是停不下来，跟个发动机一样',SELF)]))
        self.assertEqual(self.k.search('航空发动机叶片制造'),[])
    def test_new_ai_chats_are_durable_separate_from_the_real_person_and_not_style_training(self):
        self.k.remember_live('owner',[{'key':'1','text':'我下周去厦门旅行','answer':'好啊','phase':'sent','at':1792560000000}])
        self.k.close();self.k=Knowledge(self.root/'memory.sqlite3')
        found=self.k.search('去厦门旅行');self.assertTrue(found);self.assertEqual(found[0]['origin'],'live');self.assertIn('AI：好啊',found[0]['text']);self.assertEqual(self.k.examples('去厦门'),[])
    def test_catalog_only_uses_her_valid_media_and_rejects_escape_paths(self):
        folder=self.root/'media/emoji';folder.mkdir(parents=True);Image.new('RGB',(20,20),'red').save(folder/'one.png')
        records=[msg('1','',refs=[{'kind':'emoji','uri':'media/emoji/one.png'}]),msg('2','',SELF,refs=[{'kind':'emoji','uri':'media/emoji/one.png'}]),msg('3','',refs=[{'kind':'emoji','uri':'../outside.png'}])]
        catalog=collect_media(records,self.root)
        self.assertEqual(len(catalog),1);self.assertEqual(catalog[0]['uses'],1);self.assertEqual(catalog[0]['kind'],'emoji')


if __name__=='__main__':unittest.main()
