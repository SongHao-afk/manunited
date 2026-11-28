# Transcript Review Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task by task.

**Goal:** Show the speaker's words after recording and in feedback, and replace the empty pronunciation presentation with an accurate assessment status.
**Architecture:** A transcription-only FastAPI endpoint reuses validated audio preparation without creating history or requesting language feedback. The browser transcribes after recording and keeps an editable review before Analyze. Feedback always shows the saved transcript as text.
**Tech Stack:** FastAPI, HTTPX, PyAV, vanilla JavaScript, unittest, Node test runner, Playwright.
**Spec:** User request and feedback screenshot in this conversation, 2026-11-27.

## Constraints
- Preserve existing .env-only API-key loading, SQLite history, relevance rules, and language scoring.
- Do not infer a pronunciation band from a Whisper transcript or transcription confidence.
- No audio files persisted, no real user audio or real provider calls in automated tests.
- Pronunciation provider choice is pending user input; no upload to a new service before configuration.

## Tasks
- [x] Add failing API tests for transcript preview, no evaluation/history side effects, consent, invalid and silent recordings.
- [x] Add failing browser logic tests for stop-to-transcript, retry preservation and visible transcript when AI fails.
- [x] Extract existing audio validation, add POST /api/transcribe, preserve /api/attempts behavior.
- [x] Transcribe after Finish only with the explicit unchecked opt-in (or local STT), lock controls while pending, preserve audio on failure and add retry.
- [x] Display original transcript above feedback on desktop/mobile, using textContent.
- [ ] Resolve pronunciation presentation/provider based on user preference; keep explicit unsupported status without a numeric band when no audio assessor exists.
- [x] Run full Python and Node tests, inspect real Chromium UI with fake audio/provider data and temporary SQLite.
- [x] Review final diff and record verification.

## Review focus
- Time-limit auto-stop and double clicks must create only one speech-to-text request.
- Manual text and unavailable STT must remain usable.
- Transcription failure must preserve the recording and leave a retry.
- Recognition text must not be rendered as HTML.
- Feedback failure and historical answers must still show the saved transcript.

## Verification and rulings (2026-11-27)
- 75 Python tests passed with temporary SQLite; 17 Node tests passed.
- Chrome synthetic microphone check passed for editable preview, transcript result, replay, retry retention and mobile overflow; no JavaScript errors. Groq was mocked throughout.
- Fresh review found lost STT provenance; fixed, regression-tested and re-reviewed with no Important/Critical findings.
- The initial unconsented auto-upload implementation was rejected by automatic safety review before execution. The applied implementation instead requires an unchecked opt-in for automatic cloud STT or an explicit transcription button, and backend consent remains enforced.
- Mobile overflow was caused by the existing topic selector intrinsic width; min-width/width rules now let it shrink.
- The user initially chose Azure for real audio pronunciation assessment, then asked for a free alternative. No Azure integration, dependency, credential or audio upload was added. OpenPronounce local vs Gemini free-tier choice is pending. The current card explicitly says Not assessed; no numeric pronunciation band is invented.
- Existing .env, running user server and user history were not replaced or restarted. Restart the server to register the new preview endpoint.

## Superseded pronunciation scope
The user subsequently requested removal of Pronunciation and replacement with Answer development. The previous Azure/free-provider selection is closed and is not an outstanding integration task. See 2026-11-27-answer-development.md.
