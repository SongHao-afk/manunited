"""Public deployment is stateless and works without writable project storage."""
import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.config import Settings
from tests.test_core import audio_wave, fake_groq_request


class PublicAppTests(unittest.TestCase):
    def setUp(self):
        self.module = importlib.import_module('app.public')
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.data_path = Path(self.temporary.name) / 'must-not-exist'
        settings = Settings(data_dir=self.data_path, groq_api_key='fake-only', stt_provider='groq')
        with patch('sqlite3.connect', side_effect=AssertionError('No database allowed')):
            self.client = TestClient(self.module.create_app(settings))
        self.addCleanup(self.client.close)

    def test_startup_and_requests_never_create_database_or_data_directory(self):
        self.assertFalse(self.data_path.exists())
        self.assertEqual(self.client.get('/api/health').status_code, 200)
        config = self.client.get('/api/config').json()
        self.assertFalse(config['history_storage'])
        self.assertEqual(config['max_audio_bytes'], 4 * 1024 * 1024)
        self.assertNotIn('fake-only', self.client.get('/api/config').text)
        self.assertEqual(self.client.get('/api/questions').json()['total'], 571)
        self.assertEqual(len(self.client.get('/api/mock?seed=7').json()['questions']), 10)
        self.assertFalse(self.data_path.exists())

    def test_transcribe_then_evaluate_across_instances_needs_no_saved_state(self):
        fake = fake_groq_request()
        with patch('app.coach._groq_request', fake):
            preview = self.client.post('/api/transcribe', data={
                'question_id':'p1-study-1','allow_cloud_audio':'true'},
                files={'audio':('answer.wav',audio_wave(),'audio/wav')})
            self.assertEqual(preview.status_code, 200, preview.text)
            received = preview.json()
            # A different cold start must evaluate the returned text independently.
            other = TestClient(self.module.create_app(Settings(
                data_dir=self.data_path, groq_api_key='fake-only', stt_provider='groq')))
            self.addCleanup(other.close)
            result = other.post('/api/evaluate', json={
                'question_id':'p1-study-1','transcript':received['transcript'],
                'duration_seconds':received['duration_seconds'],
                'audio_metrics':received['audio_metrics'],
                'transcription_source':received['transcription_source']})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['transcript'],received['transcript'])
        self.assertIn('answer_development',result.json()['evaluation'])
        self.assertEqual([call.args[1] for call in fake.call_args_list],
                         ['audio/transcriptions','chat/completions'])
        self.assertEqual(result.headers['cache-control'],'no-store')
        self.assertFalse(self.data_path.exists())

    def test_history_stats_and_persistent_retry_routes_do_not_exist(self):
        for path in ['/api/attempts','/api/stats','/api/attempts/some-id']:
            self.assertEqual(self.client.get(path).status_code,404)
        self.assertEqual(self.client.delete('/api/attempts').status_code,404)
        self.assertEqual(self.client.post('/api/attempts/some-id/retry-feedback').status_code,404)

    def test_audio_requires_explicit_consent_and_valid_signal(self):
        fake = fake_groq_request()
        with patch('app.coach._groq_request',fake):
            r=self.client.post('/api/transcribe',data={'question_id':'p1-study-1'},
                files={'audio':('answer.wav',audio_wave(),'audio/wav')})
        self.assertEqual(r.status_code,422,r.text)
        self.assertEqual(fake.call_count,0)
        for audio in [b'bad audio',audio_wave()[:44]+bytes(64000)]:
            with self.subTest(size=len(audio)),patch('app.coach._groq_request',fake):
                r=self.client.post('/api/transcribe',data={
                    'question_id':'p1-study-1','allow_cloud_audio':'true'},
                    files={'audio':('answer.wav',audio,'audio/wav')})
                self.assertEqual(r.status_code,422,r.text)
        self.assertEqual(fake.call_count,0)

    def test_provider_failure_keeps_text_in_response_and_retry_is_text_only(self):
        payload={'question_id':'p1-study-1','transcript':
            'I really enjoy learning technology because it helps me solve new problems.'}
        from app.coach import AIUnavailable
        with patch('app.public.evaluate',side_effect=AIUnavailable('Rate limit reached')):
            failed=self.client.post('/api/evaluate',json=payload)
        self.assertEqual(failed.status_code,200)
        self.assertEqual(failed.json()['transcript'],payload['transcript'])
        self.assertIsNone(failed.json()['evaluation'])
        with patch('app.coach._groq_request',fake_groq_request()) as provider:
            retry=self.client.post('/api/evaluate',json=payload)
        self.assertIsNotNone(retry.json()['evaluation'])
        self.assertEqual([call.args[1] for call in provider.call_args_list],['chat/completions'])

    def test_input_validation_rejects_unknown_question_empty_long_or_nonfinite_values(self):
        cases=[
            {'question_id':'missing','transcript':'I study science every day.'},
            {'question_id':'p1-study-1','transcript':'   '},
            {'question_id':'p1-study-1','transcript':'x'*10001},
            {'question_id':'p1-study-1','transcript':'I enjoy science.','duration_seconds':-1},
        ]
        for payload in cases:
            with self.subTest(payload_keys=list(payload)):
                self.assertIn(self.client.post('/api/evaluate',json=payload).status_code,(404,422))
        r=self.client.post('/api/evaluate',content=
            '{"question_id":"p1-study-1","transcript":"I enjoy science.","duration_seconds":NaN}',
            headers={'Content-Type':'application/json'})
        self.assertEqual(r.status_code,422)

    def test_oversize_upload_is_rejected_before_provider(self):
        fake=fake_groq_request()
        with patch('app.coach._groq_request',fake):
            response=self.client.post('/api/transcribe',data={
                'question_id':'p1-study-1','allow_cloud_audio':'true'},
                files={'audio':('large.wav',b'x'*(4*1024*1024+1),'audio/wav')})
        self.assertEqual(response.status_code,413)
        self.assertEqual(fake.call_count,0)
