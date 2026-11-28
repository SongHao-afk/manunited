# Q3 2026 PDF import and IELTS practice redesign

Source: user-provided `BẢN 2 - QUÝ 3 _2026 - BỘ ĐỀ DỰ ĐOÁN IELTS SPEAKING.pdf`, 74 pages.
SHA-256: `227041e22180a44808561195dc410bdbf3163d9f62d5850ef4ad371555eb383b`.

Imported into `data/practice.db`, table `questions`: 571 entries — 216 Part 1 questions in 47 topics, 65 Part 2 cue cards, 290 linked Part 3 questions. Page, file, source hash and cue-card group are retained. Repeated questions under different source cue cards remain separate source entries. Existing `attempts` history is not deleted; all three existing history rows remain.

The active question/topic/mock endpoints use SQLite, not the earlier hardcoded sample list. Startup atomically installs the packaged JSON bank if its fingerprint changes, including inside Docker. Old question IDs remain accepted solely for previously opened recordings/history compatibility. Feedback retries use the saved original question and, for new attempts, a snapshot of the original cue points so later PDF revisions cannot change the task being regraded.

Source issues found:

- Pages 73–74, cue cards 64 and 65 discuss laws but their Part 3 blocks repeat travel questions. Original text/provenance is preserved; these mismatched pairings are excluded from linked Mock tests.
- Cue card 31 has three cue points in the original. No fourth cue was invented.
- Original source wording/grammar is retained. The importer removes headers/footers and joins wrapped lines; it does not silently paraphrase or manufacture questions.

The forecast PDF is practice material, not a guarantee of actual exam questions. Text in the PDF is handled as data, not executable or model instructions.

Coaching now requires structured, exact transcript quotes, corrected wording and explanation. Backend drops fabricated quotes, unchanged "corrections" and malformed correction objects. The prompt uses explicit language descriptors and requires evidence rather than awarding high bands for length or fluent-looking text alone.

`Current Practice Band` is a custom task estimate: off-topic scores are capped at 3.0 and partial relevance at 4.5. Separate language-band credit still requires sufficient verified on-topic evidence. Unclear, too-short, or missing/invalid model score outputs remain N/A rather than inventing a numeric band. Pronunciation remains N/A. These app-specific relevance caps are not official IELTS marking rules; official assessment includes four criteria, as described by [IELTS](https://ielts.org/take-a-test/test-types/ielts-academic-test/ielts-academic-format-speaking).

UI: Speakly identity is replaced with independent IELTS Speaking Practice branding, red/white/charcoal layout, source-page indication, clear question and timer cards, current practice band and specific correction cards. The application does not claim IELTS endorsement. Existing recording, 120-second Part 2 expiry and retry state are preserved.

Changed implementation: `app/question_bank.py`, packaged `app/assets/questions_q3_2026.json`, `app/db.py`, `app/main.py`, `app/coach.py`, `scripts/import_question_pdf.py`, `requirements-import.txt`, `web/app.js`, `web/index.html`, `web/styles.css`, `web/favicon.svg`, README and tests. PyPDF is only needed to re-extract; normal runtime uses the packaged JSON and SQLite. Docker already copies `app/`, including the JSON asset.

Verification: 67 Python tests and 10 Node tests pass. Chrome checks verify PDF selection/source display, real DOM grammar correction, off-topic score cap, desktop/mobile rendering with no page errors or horizontal overflow. Chrome/Edge audio tests with a native fake microphone and mocked Groq verify recording/retry/PCM fallback. The earlier full 120-second timer test remains covered; this change did not alter the audio pipeline.

Screenshots:

- [Desktop practice](../artifacts/ielts-practice-desktop.png)
- [Desktop feedback](../artifacts/ielts-feedback-desktop.png)
- [Mobile practice](../artifacts/ielts-practice-mobile.png)

Review: independent review found no Critical defects. A future-bank cue-point retry issue was reproduced with a failing test and fixed with per-attempt snapshots. Remaining deliberate limitation: null/invalid model task scores remain N/A; no numeric penalty is fabricated when the provider supplies no usable score. Real Groq grading quality was not exercised or benchmarked; provider tests are mocked and consume no quota.

Deployment: Docker image built successfully (including Linux PyAV codec wheel and clean `pip check`), container recreated and its healthcheck passed. Application is published locally at `http://127.0.0.1:8000` using the existing SQLite volume.
