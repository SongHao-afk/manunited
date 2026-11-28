"""Real codec tests; external Groq calls are replaced at the HTTP transport."""
import io
import tempfile
import unittest
import asyncio
import time
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app import audio, coach
from app.config import Settings
from app.main import create_app
from tests.test_core import audio_wave


class AudioPreparationTests(unittest.TestCase):
    def test_48khz_is_really_resampled_without_duration_or_pause_change(self):
        prepared = audio.prepare_audio(audio_wave(2, 48000, True), 'audio/wav')
        self.assertEqual(prepared.metrics['duration_seconds'], 2)
        self.assertEqual(prepared.metrics['pause_count'], 1)
        self.assertEqual(prepared.filename, 'practice.flac')
        self.assertLess(len(prepared.data), 64044)

    def test_all_speaking_durations_and_silence(self):
        for seconds in (45, 60, 120):
            with self.subTest(seconds=seconds):
                result = audio.prepare_audio(audio_wave(seconds, 48000), 'audio/wav')
                self.assertEqual(result.metrics['duration_seconds'], seconds)
                self.assertGreater(result.metrics['speech_ratio'], .9)
        silent = audio.prepare_audio(audio_wave(1).replace(audio_wave(1)[44:], bytes(32000)), 'audio/wav')
        self.assertEqual(silent.metrics['active_seconds'], 0)

    def test_webm_roundtrip_preserves_metrics_and_original_provider_bytes(self):
        import av
        source = av.open(io.BytesIO(audio_wave(3, 48000, True)))
        target = io.BytesIO()
        with av.open(target, 'w', format='webm') as container:
            stream = container.add_stream('libopus', rate=48000)
            stream.bit_rate = 32000
            for frame in source.decode(audio=0):
                for packet in stream.encode(frame):
                    container.mux(packet)
            for packet in stream.encode(None):
                container.mux(packet)
        data = target.getvalue()
        result = audio.prepare_audio(data, 'audio/webm;codecs=opus')
        self.assertEqual(result.data, data)
        self.assertEqual(result.mime_type, 'audio/webm')
        self.assertAlmostEqual(result.metrics['duration_seconds'], 3, delta=.04)
        self.assertEqual(result.metrics['pause_count'], 1)

    def test_invalid_signature_mime_and_duration_are_rejected(self):
        for data, mime in ((b'garbage', 'audio/wav'), (audio_wave(), 'audio/webm'),
                           (b'RIFF0000WAVEbroken', 'audio/wav'), (audio_wave(), 'text/plain')):
            with self.subTest(mime=mime), self.assertRaises(audio.InvalidAudio):
                audio.prepare_audio(data, mime)

    def test_truncated_wav_is_rejected_instead_of_silently_shortening_the_answer(self):
        data = audio_wave(2)
        with self.assertRaises(audio.InvalidAudio):
            audio.prepare_audio(data[:-32000], 'audio/wav')

    def test_part2_late_stop_keeps_first_120_seconds_instead_of_rejecting_answer(self):
        data=audio_wave(125)
        prepared=audio.prepare_audio(data,'audio/wav',max_duration_seconds=120)
        self.assertEqual(prepared.metrics['duration_seconds'],120)
        self.assertEqual(prepared.pcm_wav[44:],data[44:44+3840000])
        import av
        with av.open(io.BytesIO(prepared.data)) as recording:
            self.assertEqual(sum(frame.samples for frame in recording.decode(audio=0)),1920000)


class ProviderReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(data_dir=Path(tempfile.gettempdir()), groq_api_key='fake-key')

    def request(self, handler):
        real_client = httpx.Client
        with patch('app.coach.httpx.Client', side_effect=lambda **kw: real_client(
                transport=httpx.MockTransport(handler), **kw)), patch('time.sleep'):
            return coach._groq_request(self.settings, 'audio/transcriptions',
                files={'file': ('practice.webm', b'compressed-audio', 'audio/webm')})

    def test_transient_errors_retry_once_with_identical_multipart(self):
        for error in (httpx.WriteTimeout, httpx.ReadTimeout, httpx.ConnectTimeout, httpx.ConnectError):
            calls = []
            def handler(request):
                calls.append(request)
                if len(calls) == 1:
                    raise error('temporary', request=request)
                self.assertIn(b'filename="practice.webm"', request.content)
                self.assertIn(b'Content-Type: audio/webm', request.content)
                self.assertIn(b'compressed-audio', request.content)
                return httpx.Response(200, json={'text': 'Recovered'})
            with self.subTest(error=error):
                self.assertEqual(self.request(handler)['text'], 'Recovered')
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0].extensions['timeout'],
                    {'connect': 10., 'read': 120., 'write': 120., 'pool': 10.})

    def test_http_errors_do_not_automatically_repeat_chargeable_requests(self):
        for status in (400, 401, 403, 413, 429, 500, 503):
            calls = []
            def handler(request):
                calls.append(request)
                return httpx.Response(status, json={'error': {'message': 'rejected'}})
            with self.subTest(status=status), self.assertRaises(httpx.HTTPStatusError):
                self.request(handler)
            self.assertEqual(len(calls), 1)

    def test_error_messages_identify_network_phase(self):
        for error, phrase in ((httpx.WriteTimeout, 'upload'), (httpx.ReadTimeout, 'response'),
                              (httpx.ConnectTimeout, 'connect'), (httpx.ConnectError, 'connect')):
            self.assertIn(phrase, coach._provider_error(error('failed'), 'transcription').lower())

    def test_repeated_timeout_stops_after_two_calls(self):
        calls = []
        def handler(request):
            calls.append(request)
            raise httpx.WriteTimeout('still down', request=request)
        with self.assertRaises(httpx.WriteTimeout):
            self.request(handler)
        self.assertEqual(len(calls), 2)

    def test_total_deadline_bounds_a_slow_provider(self):
        self.settings = replace(self.settings, groq_total_timeout=.04)
        actual_sleep = time.sleep
        def handler(request):
            actual_sleep(.15)
            return httpx.Response(200, json={'text': 'too late'})
        start = time.monotonic()
        with self.assertRaises(httpx.ReadTimeout):
            self.request(handler)
        self.assertLess(time.monotonic() - start, .13)


class AttemptReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = Settings(data_dir=Path(self.tmp.name), groq_api_key='fake', stt_provider='groq')
        self.client = TestClient(create_app(self.settings))

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def test_same_request_id_returns_saved_transcript_without_repeating_stt(self):
        fields = {'question_id': 'p1-study-1', 'request_id': 'retry-123', 'allow_cloud_audio': 'true'}
        with patch('app.main.transcribe', return_value=('I study English every day.', 'groq_whisper')) as stt, \
             patch('app.main.evaluate', side_effect=coach.AIUnavailable('Feedback unavailable')):
            first = self.client.post('/api/attempts', data=fields,
                files={'audio': ('answer.wav', audio_wave(), 'audio/wav')})
            second = self.client.post('/api/attempts', data=fields,
                files={'audio': ('answer.wav', audio_wave(), 'audio/wav')})
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(first.json()['id'], second.json()['id'])
        self.assertEqual(stt.call_count, 1)
        self.assertEqual(self.client.get('/api/stats').json()['total_attempts'], 1)
        fields['question_id'] = 'p1-food-3'
        self.assertEqual(self.client.post('/api/attempts', data=fields).status_code, 409)

    def test_timeout_is_gateway_error_with_recording_safe_message(self):
        request = httpx.Request('POST', 'https://api.groq.com')
        def failure(*args, **kwargs):
            raise coach.TranscriptionUnavailable(coach._provider_error(
                httpx.WriteTimeout('failed', request=request), 'transcription')) from httpx.WriteTimeout('failed')
        with patch('app.main.transcribe', side_effect=failure):
            result = self.client.post('/api/attempts', data={
                'question_id': 'p1-study-1', 'allow_cloud_audio': 'true'},
                files={'audio': ('answer.wav', audio_wave(), 'audio/wav')})
        self.assertEqual(result.status_code, 504, result.text)
        self.assertIn('safe', result.json()['detail'].lower())

    def test_upload_limit_and_spoofed_mime(self):
        client = TestClient(create_app(Settings(data_dir=Path(self.tmp.name), max_audio_bytes=100)))
        result = client.post('/api/attempts', data={'question_id': 'p1-study-1'},
            files={'audio': ('answer.wav', audio_wave(), 'audio/wav')})
        self.assertEqual(result.status_code, 413)
        client.close()
        result = self.client.post('/api/attempts', data={'question_id': 'p1-study-1'},
            files={'audio': ('answer.webm', audio_wave(), 'audio/webm')})
        self.assertEqual(result.status_code, 422)

    def test_provider_statuses_and_specific_messages_reach_the_browser(self):
        for status, expected, phrase in ((401,502,'authentication'),(403,502,'permission'),
                (413,413,'too large'),(429,429,'rate limit'),(500,502,'unavailable'),(503,502,'unavailable')):
            def handler(request):
                return httpx.Response(status, json={'error': {'message': 'rejected'}})
            real_client = httpx.Client
            with self.subTest(status=status), patch('app.coach.httpx.Client', side_effect=lambda **kw:
                    real_client(transport=httpx.MockTransport(handler), **kw)):
                response = self.client.post('/api/attempts', data={
                    'question_id':'p1-study-1','allow_cloud_audio':'true'},
                    files={'audio':('answer.wav',audio_wave(),'audio/wav')})
                self.assertEqual(response.status_code, expected, response.text)
                self.assertIn(phrase,response.json()['detail'].lower())

    def test_concurrent_duplicate_submissions_transcribe_once_and_health_stays_responsive(self):
        async def run():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(self.settings)),
                    base_url='http://test') as client:
                calls = []
                def transcriber(*args):
                    calls.append(1)
                    time.sleep(.1)
                    return 'I study English every day.', 'groq_whisper'
                fields={'question_id':'p1-study-1','request_id':'concurrent','allow_cloud_audio':'true'}
                with patch('app.main.transcribe',side_effect=transcriber), patch('app.main.evaluate',
                        side_effect=coach.AIUnavailable('feedback failed')):
                    tasks=[asyncio.create_task(client.post('/api/attempts',data=fields,
                        files={'audio':('a.wav',audio_wave(),'audio/wav')})) for _ in range(2)]
                    await asyncio.sleep(.04)
                    self.assertEqual((await client.get('/api/health')).status_code,200)
                    results=await asyncio.gather(*tasks)
                self.assertEqual([r.status_code for r in results],[201,201])
                self.assertEqual(len(calls),1)
                self.assertEqual((await client.get('/api/stats')).json()['total_attempts'],1)
        asyncio.run(run())

    def test_transcript_is_already_persisted_during_evaluation_and_survives_restart(self):
        def evaluator(*args):
            saved=self.client.get('/api/attempts/persist-first')
            self.assertEqual(saved.status_code,200)
            self.assertEqual(saved.json()['transcript'],'I study English every day.')
            self.assertEqual(self.client.get('/api/attempt-status/persist-first').json()['stage'],'evaluating')
            raise coach.AIUnavailable('feedback failed')
        with patch('app.main.evaluate',side_effect=evaluator):
            first=self.client.post('/api/attempts',data={'question_id':'p1-study-1',
                'request_id':'persist-first','transcript':'I study English every day.'})
        restarted=TestClient(create_app(self.settings))
        with patch('app.main.transcribe',side_effect=AssertionError('Whisper must not run')):
            retry=restarted.post('/api/attempts',data={'question_id':'p1-study-1','request_id':'persist-first'})
        self.assertEqual(first.json()['id'],retry.json()['id'])
        self.assertEqual(restarted.get('/api/stats').json()['total_attempts'],1)
        restarted.close()

    def test_feedback_retry_waits_for_initial_evaluation_instead_of_overwriting_success(self):
        import threading
        from app.coach import validate_evaluation
        from app.questions import BY_ID
        from tests.test_core import raw_evaluation
        entered=threading.Event()
        release=threading.Event()
        calls=[]
        transcript='I study English every day because it helps me prepare for university and communicate confidently.'
        def evaluator(*args):
            calls.append(1)
            if len(calls)==1:
                entered.set()
                release.wait(timeout=2)
                raise coach.AIUnavailable('initial failed')
            return validate_evaluation(raw_evaluation('I study English every day'),BY_ID['p1-study-1'],transcript)
        async def run():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(self.settings)),base_url='http://test') as client:
                with patch('app.main.evaluate',side_effect=evaluator):
                    initial=asyncio.create_task(client.post('/api/attempts',data={
                        'question_id':'p1-study-1','request_id':'eval-race','transcript':transcript}))
                    await asyncio.to_thread(entered.wait,1)
                    retry=asyncio.create_task(client.post('/api/attempts/eval-race/retry-feedback'))
                    await asyncio.sleep(.05)
                    release.set()
                    await asyncio.gather(initial,retry)
                saved=(await client.get('/api/attempts/eval-race')).json()
                self.assertIsNotNone(saved['evaluation'])
                self.assertIsNone(saved['ai_error'])
        asyncio.run(run())
