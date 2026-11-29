import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import multimodal_settings as media


class CapabilitySettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.change=patch.object(media,'DATA',self.root);self.change.start();self.addCleanup(self.change.stop)

    def test_key_is_encrypted_never_public_and_preserved_when_omitted(self):
        self.root.joinpath('config.json').write_text('{"model":"existing","enabled":true}')
        original=self.root.joinpath('config.json').read_bytes()
        result=media.save_config({'drawing':{'base_url':'https://example.com/v1','model':'image-test'},'drawing_key':'fixture-image-key'})
        self.assertTrue(result['drawing']['has_key'])
        self.assertNotIn('fixture-image-key',json.dumps(result))
        media.save_config({'voice':{'rate':'-15%'}})
        self.assertEqual(media.private_config()['drawing_key'],'fixture-image-key')
        self.assertNotIn(b'fixture-image-key',self.root.joinpath('capabilities/drawing-key.dpapi').read_bytes())
        self.assertEqual(self.root.joinpath('config.json').read_bytes(),original)

    def test_bad_patch_does_not_change_saved_values(self):
        media.save_config({'voice':{'pitch':'+3Hz'}})
        for bad in [{'voice':{'rate':'delete all'}},{'drawing':{'max_per_day':0}},{'asr':{'max_seconds':99999}},{'voice':{'enabled':'true'}},{'drawing':{'base_url':'file:///secret'}},{'unrelated':1}]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):media.save_config(bad)
        self.assertEqual(media.public_config()['voice']['pitch'],'+3Hz')

    def test_defaults_are_free_local_and_daily_sharing_requires_explicit_targets(self):
        cfg=media.public_config()
        self.assertEqual(cfg['asr']['provider'],'local')
        self.assertEqual(cfg['voice']['provider'],'edge')
        self.assertFalse(cfg['drawing']['enabled']);self.assertFalse(cfg['videos']['daily_enabled'])
        with self.assertRaises(ValueError):media.save_config({'videos':{'daily_enabled':True}})


if __name__=='__main__':unittest.main()
