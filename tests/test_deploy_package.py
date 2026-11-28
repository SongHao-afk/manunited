"""The deployment archive must contain neither secrets nor the legacy database app."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.package_vercel import package


class DeploymentPackageTests(unittest.TestCase):
    def test_archive_is_sanitized_and_entrypoint_works_without_writable_storage(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            archive_path=package(root/'deploy.zip')
            with zipfile.ZipFile(archive_path) as archive:
                names=archive.namelist()
                self.assertIn('app/public.py',names)
                self.assertIn('run.py',names)
                self.assertIn('app/assets/questions_q3_2026.json',names)
                self.assertIn('app/.env.example',names)
                self.assertNotIn('app/main.py',names)
                self.assertNotIn('app/db.py',names)
                self.assertFalse(any(name.startswith(('data/','artifacts/','tests/')) for name in names))
                self.assertFalse(any(Path(name).name.startswith('.env') and not name.endswith('.example') for name in names))
                self.assertFalse(any(name.endswith(('.db','.db-wal','.db-shm','.pyc')) for name in names))
                for name in names:
                    self.assertIsNone(re.search(rb'gsk_[A-Za-z0-9]{20,}',archive.read(name)),name)
                staging=root/'app'
                archive.extractall(staging)
            code = '''
import pathlib,sqlite3,sys
from unittest.mock import patch
def no_write(*args,**kwargs):
    raise AssertionError("Deployment must not create a data directory or open SQLite")
with patch.object(pathlib.Path,'mkdir',side_effect=no_write),patch.object(sqlite3,'connect',side_effect=no_write):
    import index
    from fastapi.testclient import TestClient
    assert 'app.main' not in sys.modules and 'app.db' not in sys.modules
    with TestClient(index.app) as client:
        assert client.get('/api/health').json()['storage']=='none'
        assert client.get('/').status_code==200
        assert client.get('/static/app.js').status_code==200
        assert client.get('/static/history.js').status_code==200
        assert client.get('/api/attempts').status_code==404
        assert client.get('/api/config').json()['history_storage'] is False
print("Clean Vercel entrypoint passed with SQLite and directory writes blocked")
'''
            test_env={**os.environ,'VERCEL':'1','GROQ_API_KEY':'fake-deployment-key',
                      'LLM_PROVIDER':'none','STT_PROVIDER':'none'}
            test_env.pop('PYTHONPATH',None)
            completed=subprocess.run([sys.executable,'-B','-c',code],cwd=staging,
                env=test_env,capture_output=True,text=True)
            self.assertEqual(completed.returncode,0,completed.stdout+completed.stderr)
