"""Opt-in real browser/codec check with synthesized microphone and MOCK Groq.

python -X utf8 -m tests.browser_audio_check --channel chrome --seconds 120
python -X utf8 -m tests.browser_audio_check --channel msedge --seconds 3
Requires Playwright and the named browser; no real API key or microphone used.
"""
import argparse
import base64
import io
import json
import socket
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import sync_playwright

from app.audio import prepare_audio
from app.config import Settings
from app.public import create_app
from tests.test_core import fake_groq_request, audio_wave


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--channel', default='chrome')
    parser.add_argument('--seconds', type=float, default=3)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        sock.close()
        app = create_app(Settings(data_dir=Path(directory), groq_api_key='mock-only', stt_provider='groq'))
        microphone_file = Path(directory) / 'synthetic-microphone.wav'
        microphone_file.write_bytes(audio_wave(max(5, args.seconds + 5), 48000))
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning'))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        errors = []
        calls = []
        fake = fake_groq_request()
        def provider(settings, path, **kw):
            calls.append(path)
            return fake(settings, path, **kw)
        try:
            with patch('app.coach._groq_request', side_effect=provider), sync_playwright() as pw:
                browser = pw.chromium.launch(channel=args.channel, headless=True,
                    args=['--autoplay-policy=no-user-gesture-required',
                          '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
                          f'--use-file-for-fake-audio-capture={microphone_file}'])
                page = browser.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{port}')
                page.wait_for_function('state.question !== null && state.config !== null')
                # Exercise Part 2 through real page handlers, including prep separation.
                page.evaluate("async () => {await changeMode('2');}")
                assert page.locator('#recordButtonText').inner_text() == 'Start speaking'
                page.locator('#prepareButton').click()
                assert page.evaluate('state.recording === null && state.answerSeconds === 0')
                page.evaluate('finishPreparation()')
                assert page.locator('#clock').inner_text() == '02:00'
                # A fresh Part 2 must record on its very first primary click,
                # without relying on prepDone from a previous attempt.
                page.evaluate('showQuestion(state.question)')
                page.locator('#autoTranscriptConsent').check()
                page.locator('#recordButton').click()
                page.wait_for_function("state.phase === 'recording'")
                question = page.evaluate('state.answerQuestion.id')
                # Topic changes are blocked while speaking and throughout review.
                page.locator('#topicSelect').dispatch_event('change')
                assert page.evaluate('state.question.id') == question
                if args.seconds >= 120:
                    page.wait_for_function("state.phase === 'review'", timeout=135000)
                else:
                    page.wait_for_timeout(args.seconds * 1000)
                    page.evaluate('finishRecording()')
                    page.wait_for_function("state.phase === 'review'")
                page.wait_for_function("!state.busy && document.getElementById('transcriptInput').value.length > 0")
                assert page.locator('#transcriptInput').input_value().startswith('I really enjoy learning technology')
                assert calls == ['audio/transcriptions'], calls
                details = page.evaluate("""async () => ({mime: state.audioBlob.type,
                  duration:state.answerSeconds, bytes:state.audioBlob.size,
                  data:await new Promise(resolve=>{const reader=new FileReader();
                    reader.onload=()=>resolve(reader.result.split(',')[1]);reader.readAsDataURL(state.audioBlob);})})""")
                prepared = prepare_audio(base64.b64decode(details.pop('data')), details['mime'])
                assert abs(prepared.metrics['duration_seconds'] - args.seconds) < .5, (details,prepared.metrics)
                assert prepared.metrics['speech_ratio'] > .9
                assert prepared.metrics['active_seconds'] >= args.seconds - .5
                # Browser PCM fallback really resamples; check its WAV by decoding.
                fallback = page.evaluate("""async () => {
                  const samples=new Float32Array(48000);
                  for(let i=0;i<samples.length;i++)samples[i]=.25*Math.sin(2*Math.PI*180*i/48000);
                  const result=await pcmToWav([samples],48000);
                  return Array.from(new Uint8Array(await result.blob.arrayBuffer()));
                }""")
                import wave
                with wave.open(io.BytesIO(bytes(fallback))) as reader:
                    assert reader.getframerate() == 16000
                    assert reader.getnframes() == 16000
                # Fail the browser upload once, then reuse exactly the retained blob.
                page.route('**/api/evaluate', lambda route: route.abort('failed'), times=1)
                page.locator('#evaluateButton').click()
                page.wait_for_function("!state.busy && document.getElementById('evaluateButton').textContent.includes('Retry feedback')")
                assert page.evaluate('state.audioBlob.size') == details['bytes']
                page.locator('#evaluateButton').click()
                page.wait_for_function("state.phase === 'done' && !state.busy", timeout=15000)
                assert page.evaluate('state.lastAttempt.question_id') == question
                assert page.evaluate('state.lastAttempt.storage') == 'none'
                assert calls.count('audio/transcriptions') == 1, calls
                assert page.locator('#resultTranscript').inner_text() == page.evaluate('state.lastAttempt.transcript')
                assert page.locator('#resultPlayback').is_visible()
                assert page.locator('.development-card').is_visible()
                assert page.locator('#criteriaGrid .criterion').count() == 4
                artifacts=Path('artifacts')
                artifacts.mkdir(exist_ok=True)
                page.screenshot(path=str(artifacts/'transcript-feedback-desktop.png'),full_page=True)
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                page.screenshot(path=str(artifacts/'transcript-feedback-mobile.png'),full_page=True)
                page.set_viewport_size({'width':1280,'height':900})
                # Reviewing stored feedback stops both existing audio players and
                # retains the source of the original transcription on a text-only retry.
                page.evaluate('''async()=>{
                  for(const id of ['playback','resultPlayback']){
                    const player=document.getElementById(id);player.loop=true;await player.play();
                  }
                }''')
                assert page.evaluate("!document.getElementById('resultPlayback').paused")
                page.locator('[data-page="history"]').click();page.wait_for_selector('.history-item')
                page.locator('.history-open').first.click()
                assert page.evaluate("['playback','resultPlayback'].every(id=>document.getElementById(id).paused)")
                assert page.evaluate('state.transcriptionSource')=='groq_whisper'
                page.locator('#reviewAgain').click();page.locator('#evaluateButton').click()
                page.wait_for_function("state.phase==='done' && !state.busy")
                assert page.evaluate('state.lastAttempt.transcription_source')=='groq_whisper'
                assert calls.count('audio/transcriptions')==1
                # Force the actual PCM recording path as well as the standalone
                # resampling check above; restore the native recorder afterward.
                page.evaluate("""async () => {
                  discardAnswer();
                  const native = globalThis.MediaRecorder; globalThis.MediaRecorder = undefined;
                  try {await startRecording();} finally {globalThis.MediaRecorder = native;}
                }""")
                page.wait_for_timeout(1200)
                page.evaluate('finishRecording()')
                page.wait_for_function("state.phase === 'review'")
                fallback_capture = page.evaluate("async () => Array.from(new Uint8Array(await state.audioBlob.arrayBuffer()))")
                with wave.open(io.BytesIO(bytes(fallback_capture))) as reader:
                    assert reader.getframerate() == 16000
                    assert 1.05 < reader.getnframes() / 16000 < 1.5
                assert prepare_audio(bytes(fallback_capture), 'audio/wav').metrics['active_seconds'] > 1
                page.evaluate('discardAnswer()')
                for mode in ('1','3','mock'):
                    page.evaluate('(mode) => changeMode(mode)', mode)
                    assert page.evaluate('state.question !== null')
                assert not errors, errors
                details.update(decoded_duration=prepared.metrics['duration_seconds'],
                    pcm48k_bytes=44 + int(args.seconds * 48000 * 2), browser=args.channel,
                    errors=errors, groq='mocked', fallback_16khz=True, retry_retained=True)
                print(json.dumps(details, indent=2))
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == '__main__':
    main()
