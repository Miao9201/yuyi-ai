import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import service_secrets as sec

class ServiceTests(unittest.TestCase):
    def test_secrets_use_explicit_environment_or_file(self):
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/'secret';file.write_text('fixture-secret\n',encoding='utf8')
            with patch.dict(os.environ,{'YUYI_FIXTURE_FILE':str(file)},clear=True):self.assertEqual(sec.secret('YUYI_FIXTURE'),'fixture-secret')
            with patch.dict(os.environ,{'YUYI_FIXTURE':'prefer-env','YUYI_FIXTURE_FILE':str(file)},clear=True):self.assertEqual(sec.secret('YUYI_FIXTURE'),'prefer-env')

    def test_service_mode_required_and_cloud_never_copies_live_data(self):
        with patch.dict(os.environ,{},clear=True),self.assertRaises(ValueError):sec.crypt(b'private')
        root=Path(__file__).resolve().parent
        docker=(root/'cloud/Dockerfile').read_text(encoding='utf8');compose=(root/'cloud/compose.yaml').read_text(encoding='utf8')
        self.assertNotIn('COPY . .',docker);self.assertIn('.clean-release-source',docker)
        self.assertNotIn('latest',compose);self.assertNotIn('network_mode: host',compose)
        self.assertIn('127.0.0.1:7788:7788',compose);self.assertIn('yuyi-data:/app/data:ro',compose)

if __name__=='__main__':unittest.main()
