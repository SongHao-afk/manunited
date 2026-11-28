# Speakly audio reliability implementation plan

**Goal:** Implement the supplied audio upload/Whisper timeout task in Speakly v2.4.
**Architecture:** Prefer browser MediaRecorder Opus at 32 kbps. Use PyAV's bundled FFmpeg libraries (no external executable) for bounded decoding and real mono/16 kHz resampling. Keep compressed uploads for Groq and compute the existing metrics on decoded PCM in a worker. Use stable request IDs, persisted transcripts, and separate feedback retries to preserve answers.
**Tech stack:** FastAPI, HTTPX, SQLite, PyAV, Web Audio/MediaRecorder, unittest and Node tests.
**Spec:** User attachment Pasted text.txt, TASK: FIX SPEAKLY AUDIO UPLOAD / GROQ WHISPER TIMEOUT.

Constraints: no changes to strict relevance/schema/grading; no permanent audio storage; no real Groq calls in automated tests; preserve existing SQLite history and .env.

Review focus: final MediaRecorder chunk; WAV resampling duration and aliasing; duplicate concurrent submissions; lost response after transcription; question/session changes during microphone permission and upload.

1. Audio: write failing tests for 48 kHz WAV, 45/60/120 s, WebM/Opus, silence, malformed/MIME mismatch and limits. Implement prepare_audio with bounded decode, mono PCM metrics and compact provider payload. Add PyAV to requirements/Docker documentation. Run audio tests.
2. Provider: write failing transport tests for connect/write/read/network, 401/403/413/429/5xx, exact multipart metadata, one retry and bounded total time. Implement explicit timeouts and error mapping without touching grading. Run provider and existing tests.
3. API: write failing tests for request identity, duplicates, preserved transcript and feedback-only retry. Offload preparation; persist before evaluation; expose truthful stage status; reject mismatched reused IDs. Run API tests.
4. Browser: write executable Node tests for recorder selection/fallback, stop final chunk, retry preservation, double Analyze and question lock. Implement recorder and review/retry states, real progress polling and stable attempt ID. Run Node tests.
5. Verify full Python/JS suites, startup/config and Docker when available. Measure 120 s synthetic files; document measurements separately from real speech accuracy and microphone/network checks.

Execution: inline, as explicitly requested by the user. This directory is not a Git repository; no worktree or commits are possible. No design approval pause is needed for the already authorized implementation.

## Execution ledger

- Audio preparation tests RED→GREEN: real PyAV resampling/FLAC, WebM, 45/60/120 s, signatures and truncated PCM. Decoder's acceptance of truncated WAV was reproduced and fixed with RIFF length validation.
- Provider tests RED→GREEN: phase-specific messages/timeouts, identical multipart on one retry, HTTP errors do not retry, shared wall-clock deadline.
- API tests RED→GREEN: stable IDs, restart-safe transcript persistence, duplicate/concurrent requests, correct gateway errors, feedback retry never uploads audio.
- Browser tests RED→GREEN: format fallback, final chunk, retained retry, double Analyze, timeout abort, Part 2 preparation, pending-permission identity lock and background meter handling.
- Final reviewer: independent audio_review agent found three Important issues. Each was reproduced with a failing test and fixed: pending permission Type answer bypass; concurrent feedback overwrite; animation-only silence veto. No Critical findings or deferred minors reported.
- Ruling: use PyAV binary wheels with bundled FFmpeg libraries rather than a separately installed executable — supports Windows and Docker with one declared dependency — unusual CPU/Python platforms without wheels must use the documented supported Python/Docker route.
- Ruling: in-flight request locks remain process-local in the existing single-worker deployment — avoids a new job service/schema migration — multi-worker deployments need shared job ownership before scaling.
- Ruling: physical microphone and real Groq checks are not claimed — all provider tests were mocked to avoid quota use — real speech accuracy and network behavior remain unverified.
- Full verification: 59 Python tests and 9 Node tests passed, including a second full Python run in an isolated freshly installed environment. Isolated pip check passes. Chrome 120.06 s decoded/494332 bytes, Chrome and Edge 3 s checks passed with native fake microphone and mocked Groq. Docker Compose validates; Engine unavailable for container build. Global pip check revealed an unrelated numba/numpy conflict, not present in the isolated environment.
- User follow-up: Part 2 must automatically retain its first 120 s without Finish. Tests RED→GREEN for numeric/string part IDs, a stalled visual interval, and first-120-second cropping of a late 125-second recording. Added independent expiry timer, recorder event watchdog, explicit auto-stop review copy, and backend bounded Part 2 decoding. Full-length Chrome rerun passed: 120.00 s decoded, 494086 bytes, no Finish click, recording retained through an upload failure, one successful Whisper call and one attempt. Actual PCM fallback recording/resampling also passed in the browser.
