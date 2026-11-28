"""Transcript preview must not evaluate or save an unfinished answer."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.test_core import audio_wave, fake_groq_request


class TranscriptPreviewTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.client = TestClient(create_app(Settings(
            data_dir=Path(temporary.name), groq_api_key='fake-key', stt_provider='groq')))
        self.addCleanup(self.client.close)

    def preview(self, content=None, consent='true'):
        return self.client.post('/api/transcribe', data={
            'question_id': 'p1-study-1', 'allow_cloud_audio': consent},
            files={'audio': ('answer.wav', audio_wave() if content is None else content, 'audio/wav')})

    def test_preview_returns_words_without_feedback_or_history_entry(self):
        fake = fake_groq_request()
        with patch('app.coach._groq_request', fake):
            response = self.preview()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['transcript'],
            'I really enjoy learning technology because it helps me solve new problems.')
        self.assertEqual(response.json()['transcription_source'], 'groq_whisper')
        self.assertEqual(response.json()['duration_seconds'], 2.0)
        self.assertEqual([call.args[1] for call in fake.call_args_list], ['audio/transcriptions'])
        self.assertEqual(self.client.get('/api/attempts').json()['attempts'], [])

    def test_preview_requires_cloud_upload_consent(self):
        fake = fake_groq_request()
        with patch('app.coach._groq_request', fake):
            response = self.preview(consent='false')
        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(fake.call_count, 0)

    def test_preview_rejects_invalid_and_silent_audio_before_provider(self):
        wav = audio_wave()
        for content in (b'invalid audio', wav[:44] + bytes(len(wav) - 44)):
            with self.subTest(kind='invalid' if content == b'invalid audio' else 'silent'):
                fake = fake_groq_request()
                with patch('app.coach._groq_request', fake):
                    response = self.preview(content)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(fake.call_count, 0)


    def test_analyze_after_preview_reuses_reviewed_text_without_second_transcription(self):
        fake = fake_groq_request()
        with patch('app.coach._groq_request', fake):
            preview = self.preview()
            words = preview.json()['transcript']
            response = self.client.post('/api/attempts', data={
                'question_id': 'p1-study-1', 'transcript': words, 'allow_cloud_audio': 'false',
                'transcription_source': preview.json()['transcription_source']},
                files={'audio': ('answer.wav', audio_wave(), 'audio/wav')})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()['transcript'], words)
        self.assertEqual(response.json()['transcription_source'], 'groq_whisper')
        self.assertTrue(response.json()['cloud_audio_used'])
        self.assertEqual([call.args[1] for call in fake.call_args_list],
                         ['audio/transcriptions', 'chat/completions'])
        self.assertEqual(len(self.client.get('/api/attempts').json()['attempts']), 1)
