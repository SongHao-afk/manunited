# Audio upload / Whisper reliability — 2026-11-04

## Confirmed code problems

- Browser PCM WAV used the device sample rate. At 48 kHz mono, 120 s is 11,520,044 bytes; stereo doubles the PCM payload.
- Server accepted only PCM WAV and calculated energy metrics on the ASGI event loop.
- HTTPX used `Timeout(60, connect=10)`, including a 60 s write inactivity limit. No network retry existed. All STT failures became HTTP 422 with a generic message.
- A repeated Analyze request created a fresh history ID and could repeat Whisper. Transcript persistence occurred only after feedback finished.

These facts explain avoidable payload/work and poor recovery. They do not prove the production network's exact reason for WriteTimeout; no real Groq/network trace was captured.

## Implemented behavior

Browser tries MediaRecorder WebM/Opus, then Ogg/Opus, then MP4, each checked with `isTypeSupported`, requesting 32 kbps. Without an available recorder, the PCM fallback uses OfflineAudioContext filtering/resampling to mono 16 kHz, PCM16 WAV. It does not just rewrite the sample rate. The last MediaRecorder data chunk is collected before tracks stop.

PyAV decodes one audio track, validates MIME/container signatures and bounded decoded duration (0.3–200 s), and computes the existing energy/pause/silence metrics on genuine mono/16 kHz PCM in a worker. Compressed provider payloads retain their original bytes. WAV uploads are normalized and losslessly encoded as FLAC for Groq. Input size limit remains 16 MiB. Multipart uses the detected filename extension and Content-Type; audio is never base64 encoded for Groq or saved in SQLite.

Connect/read/write/pool inactivity timeouts are 10/120/120/10 s. A shared 250 s wall-clock deadline covers a provider call, including at most one timeout/network retry after 0.5 s. No automatic HTTP 400/401/403/413/429/5xx retries. Existing schema-specific 400 feedback fallback is retained. Retrying after an ambiguous network failure may consume provider quota twice. The browser aborts a stalled overall analysis at 540 s; progress polling uses a 5 s deadline.

Timeouts map to HTTP 504; connection/provider failures to 502; provider 429/413 retain their status. A server API-key failure maps to 502 with an authentication-specific message, not a login challenge for the local user. User/input validation remains 422. Existing strict feedback schema, prompt, evidence gate and pronunciation N/A are unchanged.

The browser retains recording, question, session and request ID on failure. The server stores transcript/metrics before requesting feedback. Stable IDs and bounded striped locks prevent duplicate attempts within the single-process application; saved IDs survive restart. Feedback retries share the same lock and consume only stored text. Existing successful feedback is retained if a later re-evaluation fails. Cross-process in-flight deduplication is not provided; keep the existing one-worker deployment. Audio in browser memory does not survive reload/tab closure. Discard/new recording explicitly releases it.

Display phases follow server status polling. Completion appears only after feedback is returned. Meter animation is advisory for compressed recordings because background tabs can pause animation frames; server silence detection reads actual samples.

Part 2 has a separate 60 s preparation stage and a fresh 120 s recording window pinned to recorder start time. A dedicated one-shot expiry timer stops recording even when the visual interval does not tick; MediaRecorder data events also enforce expiry. The UI explicitly reports automatic capture. If the browser finalizes late, server decoding retains the first 120 s, losslessly re-encodes that bounded PCM as FLAC and sends only that portion to Whisper. Normal shorter compressed recordings remain unchanged. The capped portion is saved with the same original question/session; no Finish click is required before Analyze.

Changed files: `web/app.js`, `web/index.html`, `app/audio.py`, `app/coach.py`, `app/main.py`, `app/config.py`, `requirements.txt`, `Dockerfile`, `compose.yaml`, `.env.example`, `.gitignore`, `.dockerignore`, `README.md`, `tests/test_strict.py`; new codec/API tests `tests/test_audio_pipeline.py`, Node tests `tests/audio_ui.test.cjs`, optional browser test `tests/browser_audio_check.py`, this report and the implementation plan. No `.env` values or existing SQLite history were replaced.

## Measurements and validation

Chrome headless, native fake microphone reading a generated 180 Hz PCM tone, actual Part 2 timer auto-stop:

| Item | Result |
|---|---:|
| Browser retained recording | 120.00 s |
| Decoded recording | 120.00 s |
| WebM/Opus size | 494,086 bytes |
| Original 120 s / 48 kHz mono PCM16 WAV | 11,520,044 bytes |
| Reduction | 95.7% |

This measures generated audio, not speech accuracy. The Opus size varies with content. Edge's 3 s native fake-microphone test produced 12,493 bytes and decoded 3.00 s. Both browser checks covered the real page, final chunks, topic lock, interrupted upload/retry, one STT call, one history row, real browser WAV resampling, Part 1/3/Mock selection and no page JavaScript errors. Groq responses were mocked.

An earlier test used a Web Audio oscillator as the synthetic input; its 120 s wall-clock run decoded to 119.4 s under load. The check was changed to native fake-microphone capture from a WAV file to avoid conflating audio-render scheduling with captured microphone duration. That test setup result is not evidence of real-microphone behavior.

Automated checks:

```powershell
python -m unittest discover -v
node --test tests/audio_ui.test.cjs
node --check web/app.js
python -m pip check
docker compose config --quiet
```

Optional browser checks (install Playwright separately; use installed Chrome/Edge):

```powershell
python -m pip install playwright
python -X utf8 -m tests.browser_audio_check --channel chrome --seconds 120
python -X utf8 -m tests.browser_audio_check --channel msedge --seconds 3
```

All 59 Python tests and 9 Node tests pass. Python tests exercise real WAV48k/FLAC/WebM codecs, 45/60/120 s durations, metrics, invalid MIME/signatures/truncated WAV, silence, size limits, HTTP transport failures/retry bounds/deadline, provider status mapping, concurrent duplicates, persistence before evaluation, restart recovery, feedback concurrency, first-120-second cropping and the existing strict grading suite. Node tests exercise recorder format fallback, final chunk order, preparation timing, question lock during pending permission, double Analyze, retained upload retries, browser aborts, background-tab meter behavior and automatic Part 2 expiry without UI interval ticks. The final Chrome 120 s run also tested actual PCM fallback microphone capture, automatic expiry without clicking Finish, and successful retry analysis using exactly one STT call.

Not verified: physical microphone capture, real English speech/transcript accuracy, real Groq latency/quota/network recovery, Safari/Firefox runtime, and Docker image build/container execution. Docker Engine was not running; Compose configuration validation succeeded. No API key was used for tests. No claim is made that all network timeouts are eliminated.

Dependency note: the shared system Python has an unrelated pre-existing `numba 0.61.2` / `numpy 2.4.3` version conflict. A separate `.venv-audio-check` was created from project requirements, and its `pip check` reports no broken requirements. It is excluded from source control and Docker build context. Latest Starlette emits a test-client deprecation warning for HTTPX; tests still execute.
