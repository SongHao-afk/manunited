"""Settings must read the API key from the project file, not the shell."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import config


class SettingsFileTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.env_path = self.root / '.env'
        root_patch = patch.object(config, 'PROJECT_ROOT', self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)
        environment_patch = patch.dict(os.environ, {'GROQ_API_KEY': 'stale-shell-key'}, clear=True)
        environment_patch.start()
        self.addCleanup(environment_patch.stop)

    def test_file_key_wins_over_stale_shell_key_and_is_reread(self):
        self.env_path.write_text('GROQ_API_KEY=first-file-key\n', encoding='utf-8')
        self.assertEqual(config.load_settings().groq_api_key, 'first-file-key')
        self.env_path.write_text('GROQ_API_KEY=updated-file-key\n', encoding='utf-8')
        self.assertEqual(config.load_settings().groq_api_key, 'updated-file-key')

    def test_loading_settings_does_not_change_process_environment(self):
        self.env_path.write_text('GROQ_API_KEY=file-key\nGROQ_MODEL=file-model\n', encoding='utf-8')
        before = dict(os.environ)
        settings = config.load_settings()
        self.assertEqual(settings.groq_model, 'file-model')
        self.assertEqual(dict(os.environ), before)

    def test_missing_or_empty_file_key_never_falls_back_to_shell_key(self):
        for content in (None, 'STT_PROVIDER=groq\n', 'GROQ_API_KEY=\n'):
            with self.subTest(content=content):
                if content is None:
                    self.env_path.unlink(missing_ok=True)
                else:
                    self.env_path.write_text(content, encoding='utf-8')
                settings = config.load_settings()
                self.assertEqual(settings.groq_api_key, '')
                self.assertFalse(settings.ai_enabled)
                self.assertFalse(settings.cloud_stt_available)

    def test_environment_can_still_set_docker_data_directory(self):
        self.env_path.write_text('GROQ_API_KEY=file-key\nAPP_DATA_DIR=local-data\n', encoding='utf-8')
        data_path = self.root / 'container-data'
        os.environ['APP_DATA_DIR'] = str(data_path)
        self.assertEqual(config.load_settings().data_dir, data_path.resolve())


    def test_vercel_reads_server_environment_without_a_dotenv_file(self):
        with patch.dict(os.environ, {'VERCEL':'1','GROQ_API_KEY':'vercel-private-key'}, clear=True):
            settings=config.load_settings()
            self.assertEqual(settings.groq_api_key,'vercel-private-key')
            self.assertLessEqual(settings.max_audio_bytes,4*1024*1024)

    def test_app_dotenv_is_supported_locally_without_mutating_environment(self):
        app_dir=self.root/'app'
        app_dir.mkdir()
        (app_dir/'.env').write_text('GROQ_API_KEY=app-file-key\n',encoding='utf-8')
        before=dict(os.environ)
        self.assertEqual(config.load_settings().groq_api_key,'app-file-key')
        self.assertEqual(dict(os.environ),before)


if __name__ == '__main__':
    unittest.main()
