# Browser History and Progress Implementation Plan

> Execution: implement inline with superpowers:executing-plans; existing source checkout is the user-authorized target. No push or publication.

**Goal:** Restore Practice history and My progress while hosting only on Vercel, using IndexedDB in each browser.
**Spec:** User wants both removed features back and suggests local browser storage; no external service. Persist question snapshots, transcript, metrics and feedback, never recordings or keys. Reload preserves history; clearing site data, changing origin or device does not. Server remains stateless.
**Architecture:** web/history.js owns browser persistence and pure progress aggregation. app.js saves each evaluated answer, replaces a result on text-only feedback retry, lists/opens/deletes history, and renders progress locally. IndexedDB failures leave the current feedback usable with a visible warning.
**Approach:** IndexedDB is selected for structured feedback and asynchronous writes; localStorage has a smaller synchronous storage surface, and a cloud DB would introduce an unnecessary service. Existing page styles are reused.

## Constraints and review focus
- No app.main/app.db import, persistent server API, external DB, new dependency, real-key request or audio persistence.
- History opens its own question and transcript with no stale audio from the current answer. No LLM request for viewing history.
- Progress averages only scored, eligible, verified on-topic language estimates; off-topic capped task bands do not inflate language progress.
- Storage errors and unavailable/private storage must not lose the current result or report a successful save.
- Multiple tabs read the shared DB; loading views always refreshes it. Deletion requires explicit user confirmation.
- All transcript/feedback text is rendered as text; no HTML injection.

## Task 1: Browser persistence and progress
- [x] Write Node tests for snapshot exclusions and progress gating; verify RED.
- [x] Implement web/history.js createStore/save/list/remove/clear and summarize.
- [x] Run Node tests; verify GREEN.

## Task 2: Restore navigation, history and progress
- [x] Write a real-Chrome browser test: evaluate, reload, reopen, no audio/extra provider request, retry replacement, deletion, isolation and storage failure; verify RED.
- [x] Add UI sections and app.js integration, keeping recording locks and current answer behavior.
- [x] Update former stateless browser navigation expectations, docs and asset version; keep server tests unchanged.
- [x] Run Python/Node/browser suites, inspect desktop/mobile screenshots and review source changes.
- [x] Rebuild sanitized ZIP; report deployment remains a user Git push and Vercel redeploy.

## Review and verification ledger
- Node contract tests RED before web/history.js existed, then GREEN (3); complete audio/history JavaScript suite GREEN (21).
- Real Chrome history test RED before navigation existed, then GREEN: reload/reopen, retry replacement, profile isolation, deletion/clear, storage rejection and responsive desktop/mobile views.
- Reviewer found multi-tab overwrite/deleted-record resurrection, unguarded transcript edits, delayed startup overwriting restored feedback, and hidden audio continuing playback. Regression tests reproduced these before fixes.
- Applied transactional revision checks, current-copy save status refresh, edit guards, transcription provenance preservation, startup request guard and explicit pause/remove/load for both audio players.
- Focus regression RED demonstrated an incorrect Saved status after another tab deletes the answer; refresh now checks saved practice copies on focus too.
- Tests use synthetic audio and mocked Groq; no real key/provider request, server DB write or publication.
- Source remains in the existing user checkout; no branch reset, push or deploy performed.

Final checks: 91 Python tests and 21 JavaScript tests passed. Four Chrome checks (history, conflicts/startup/focus, audio/provenance, feedback) passed with mocked Groq. Sanitized ZIP rebuilt with web/history.js; archive integrity and secret/data exclusions passed. All reviewer Important findings resolved and covered by regressions. No publication performed.
