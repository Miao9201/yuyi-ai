import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
import urllib.error
from settings import ROOT,protect

class QQConsoleTests(unittest.TestCase):
    def test_shared_multi_reply_defaults_persistence_and_limits(self):
        endpoint='/api/reply-format'
        expected={'multiReplyEnabled':True,'multiReplyMaxMessages':3,'multiReplyMaxChars':200}
        self.assertEqual(json.loads(self.request(endpoint)[2]),{'ok':True,**expected})
        custom={**expected,'multiReplyEnabled':False,'multiReplyMaxMessages':10,'multiReplyMaxChars':80}
        self.assertEqual(self.request(endpoint,custom)[0],200)
        for patch in ({'multiReplyMaxMessages':11},{'multiReplyMaxChars':201},{'multiReplyMaxChars':2.5}):
            self.assertEqual(self.request(endpoint,{**custom,**patch})[0],400)
        self.assertEqual(json.loads(self.request(endpoint)[2]),{'ok':True,**custom})
        config=json.loads((self.root/'upstream-v1.2.0/data/config.json').read_text(encoding='utf8'))
        self.assertEqual(config['defaultPersona'],'linmuwan')

    def test_diagnostic_export_includes_only_known_metadata(self):
        folder=self.root/'data/reply-diagnostics';folder.mkdir()
        items=[
            {'at':'2026-11-29T02:00:00.100Z','stage':'sent','trace':'aabbccddeeff','ms':15,'body':'private fixture'},
            {'at':'2026-11-29T02:00:00.000Z','stage':'private fixture'},
        ]
        (folder/'wechat.jsonl').write_text('\n'.join(map(json.dumps,items)),encoding='utf8')
        code,headers,raw=self.request('/api/reply-diagnostics?download=1&platform=wechat')
        self.assertEqual(code,200)
        self.assertIn('attachment',headers['Content-Disposition'])
        self.assertIn(b'aabbccddeeff',raw)
        self.assertNotIn(b'private fixture',raw)
        self.assertEqual(json.loads(self.request('/api/reply-diagnostics?platform=qq')[2])['text'],'')

    def test_legacy_panel_stores_new_key_encrypted_and_only_reports_presence(self):
        file=self.root/'upstream-v1.2.0/data/config.json'
        file.write_text(json.dumps({'visionApiKey':''}),encoding='utf8')
        code,_,raw=self.request('/api/config',{'patch':{'visionApiKey':'test-key-1'}})
        self.assertEqual(code,200,raw)
        self.assertEqual(json.loads(file.read_text(encoding='utf8'))['visionApiKey'],'')
        self.assertNotIn(b'test-key-1',(self.root/'data/legacy-api-keys.dpapi').read_bytes())
        self.assertEqual(json.loads(self.request('/api/config')[2])['items'][0]['value'],'<已设置>')

    def test_malformed_request_path_is_rejected_without_stopping_console(self):
        import http.client
        for path in ('/%ZZ', '/%E0%A4%A'):
            connection=http.client.HTTPConnection('127.0.0.1',int(self.base.rsplit(':',1)[1]),timeout=3)
            try:
                connection.request('GET',path)
                response=connection.getresponse()
                self.assertEqual(response.status,400)
                response.read()
            finally:connection.close()
            self.assertEqual(self.request('/api/health')[0],200)

    def test_semantic_moderation_and_custom_suffix_persist_without_a_name_or_wechat_changes(self):
        code,_,raw=self.request('/api/qq/config',{'semanticModeration':True,'moderationAction':'reply','moderationReply':'停止骚扰。'})
        self.assertEqual(code,200,raw);cfg=json.loads(raw)['config']
        self.assertEqual(cfg['moderationReply'],'停止骚扰。');self.assertEqual(cfg['moderationAction'],'reply')
        self.assertTrue(cfg['semanticModeration']);self.assertTrue(cfg['wechatEnabled'])
        self.assertEqual(cfg['keywords'],['DS','ds','DeepSeek','deepseek','鲸鱼娘','大肥鱼','肥鱼','小鲸鱼'])
        self.assertEqual(self.request('/api/qq/config',{'moderationAction':'bad'})[0],400)
        self.assertEqual(json.loads(self.request('/api/qq/config')[2])['config']['moderationAction'],'reply')

    def test_health_is_independent_of_qq_login_and_returns_only_local_identity(self):
        import hashlib
        self.assertEqual(self.request('/api/qq/config',{'enabled':True})[0],200)
        (self.root/'qq_runtime.py').write_text("raise RuntimeError('QQ status must not be queried by health')",encoding='utf8')
        code,_,raw=self.request('/api/health');self.assertEqual(code,200,raw)
        data=json.loads(raw)
        own=hashlib.sha256(os.path.normcase(str(self.root.resolve())).encode('utf8')).hexdigest()
        self.assertEqual(data,{'ok':True,'appId':'ai-yuyi','instanceId':own})

    def test_qq_referenced_persona_cannot_be_deleted_or_renamed(self):
        self.assertEqual(self.request('/api/qq/config',{'persona':'linmuwan','groupPersona':'linmuwan'})[0],200)
        for endpoint,body in [('/api/personas/delete',{'name':'linmuwan'}),('/api/personas/rename',{'from':'linmuwan','to':'renamed'})]:
            self.assertEqual(self.request(endpoint,body)[0],400)
            self.assertTrue((self.root/'upstream-v1.2.0/personas/linmuwan.md').is_file())

    def test_platform_switches_have_separate_write_boundaries(self):
        self.assertEqual(self.request('/api/wechat/config',{'enabled':False})[0],200)
        config=json.loads(self.request('/api/qq/config')[2])['config']
        self.assertFalse(config['wechatEnabled']);self.assertFalse(config['enabled'])
        self.assertEqual(self.request('/api/qq/config',{'enabled':True})[0],200)
        self.assertFalse(json.loads(self.request('/api/wechat/config')[2])['config']['enabled'])
        self.assertEqual(self.request('/api/qq/config',{'wechatEnabled':True})[0],400)
        self.assertEqual(self.request('/api/wechat/config',{'enabled':True,'groups':['200001']})[0],400)

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);project=self.root/'upstream-v1.2.0';project.mkdir()
        for folder in ('console','src'):shutil.copytree(ROOT/'upstream-v1.2.0'/folder,project/folder)
        (project/'personas').mkdir();shutil.copy2(ROOT/'upstream-v1.2.0/personas/linmuwan.md',project/'personas/linmuwan.md')
        shutil.copy2(ROOT/'upstream-v1.2.0/package.json',project/'package.json')
        for name in ('settings.py','api_settings.py','account_store.py','runtime_paths.py','qq_settings.py','qq_runtime.py','persona.py','core.py','service_secrets.py'):shutil.copy2(ROOT/name,self.root/name)
        (project/'data').mkdir();(self.root/'data').mkdir()
        (project/'data/config.json').write_text(json.dumps({'desktopAdapterEnabled':True,'defaultPersona':'linmuwan'}),encoding='utf8')
        (self.root/'data/config.json').write_text(json.dumps({'transport':'ilink','enabled':True,'run_id':'fixture'}),encoding='utf8')
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        self.base='http://127.0.0.1:'+str(port)
        env={**os.environ,'WX_CONSOLE_HOST':'127.0.0.1','WX_CONSOLE_PORT':str(port),'WX_DESKTOP_PYTHON':sys.executable}
        self.log=(self.root/'fixture.log').open('w');self.addCleanup(self.log.close)
        self.proc=subprocess.Popen(['node',str(project/'console/server.mjs')],cwd=project,env=env,stdout=self.log,stderr=self.log,creationflags=subprocess.CREATE_NO_WINDOW)
        self.addCleanup(self.stop)
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            try:self.request('/api/state');break
            except (OSError,ValueError):time.sleep(.05)

    def stop(self):
        if self.proc.poll() is None:self.proc.terminate();self.proc.wait(timeout=5)

    def request(self,path,body=None,origin=None):
        headers={'content-type':'application/json'}
        if origin:headers['Origin']=origin
        req=urllib.request.Request(self.base+path,data=json.dumps(body).encode('utf8') if body is not None else None,headers=headers)
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req,timeout=8) as res:return res.status,res.headers,res.read()
        except urllib.error.HTTPError as exc:return exc.code,exc.headers,exc.read()

    def test_qq_config_api_is_persistent_validated_local_only_and_hides_token(self):
        code,_,raw=self.request('/api/qq/config');self.assertEqual(code,200,raw)
        self.assertFalse(json.loads(raw)['config']['enabled'])
        payload={'privateUsers':['100001'],'groups':['200001'],'probability':0.25,'activeHourSlots':[8,9,22,23]}
        code,_,raw=self.request('/api/qq/config',payload);self.assertEqual(code,200,raw)
        self.assertEqual(json.loads(self.request('/api/qq/config')[2])['config']['groups'],['200001'])
        self.assertEqual(json.loads(self.request('/api/qq/config')[2])['config']['activeHourSlots'],[8,9,22,23])
        file=self.root/'data/qq/connection.dpapi';file.write_bytes(protect(b'PRIVATE_QQ_FIXTURE_TOKEN'))
        self.assertNotIn(b'PRIVATE_QQ_FIXTURE_TOKEN',self.request('/api/qq/config')[2])
        for bad in ({'token':'bad'},{'groups':['../bad']},{'enabled':'true'},{'groupPersona':'private_fixture'}):
            self.assertNotEqual(self.request('/api/qq/config',bad)[0],200)
        self.assertEqual(self.request('/api/qq/config',payload,origin='https://foreign.example')[0],403)
        code,_,raw=self.request('/api/qq/state');self.assertEqual(code,200,raw);self.assertFalse(json.loads(raw)['installed'])
        self.assertEqual(self.request('/qq-ui.js')[0],200)
        self.assertIn(b'qqPrivateUsers',self.request('/')[2])

    def test_overview_reports_qq_only_mode_and_qq_log(self):
        self.request('/api/wechat/config',{'enabled':False})
        code,_,body=self.request('/api/qq/config',{'enabled':True})
        self.assertEqual(code,200,body)
        code,_,body=self.request('/api/state');self.assertEqual(code,200,body)
        data=json.loads(body)
        self.assertEqual(data['platforms'],{'wechat':False,'qq':True})
        self.assertFalse(data['qq']['installed'])
        folder=self.root/'data/qq';folder.mkdir(exist_ok=True)
        (folder/'run.log').write_text('QQ synthetic log entry',encoding='utf8')
        (self.root/'data/run.log').write_text('WX synthetic log entry',encoding='utf8')
        self.assertIn(b'QQ synthetic log entry',self.request('/api/logs')[2])
        self.assertNotIn(b'WX synthetic log entry',self.request('/api/logs?platform=qq')[2])
        self.assertNotIn(b'QQ synthetic log entry',self.request('/api/logs?platform=wechat')[2])
        self.assertEqual(self.request('/api/logs?platform=unknown')[0],400)

if __name__=='__main__':unittest.main()
