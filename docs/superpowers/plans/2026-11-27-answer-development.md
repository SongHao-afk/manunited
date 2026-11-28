# Answer Development Replacement Plan

> **For agentic workers:** Use superpowers:executing-plans for inline implementation.

**Goal:** Remove Pronunciation from the product and replace its fourth feedback card with useful question-specific answer-development coaching using the existing Groq call.
**Spec:** The user explicitly requested removal of Pronunciation and a useful replacement. Keep the already implemented original transcript display.
**Architecture:** Three numeric language criteria stay unchanged. A separate non-numeric answer_development object contains a status, reason, verified evidence quote, next step and optional incomplete sentence starter. Store it with the existing evaluation JSON. Historic results fall back to their existing priorities.
**Tech stack:** Existing FastAPI, Groq JSON Schema, SQLite, vanilla JS, unittest, Node and Playwright.

## Constraints
- No Azure/Gemini/local pronunciation integration, new keys, new provider calls or score averaging changes.
- Do not invent student biography or quote evidence absent from the transcript.
- Off-topic answers must receive answer-the-question guidance, not development praise.
- Remove visible obsolete Pronunciation labels and notices; ignore legacy pronunciation scores.
- Preserve existing transcript/consent/recording behavior and user history.

## Tasks
- [x] Write failing Python and Node behavior tests.
- [x] Add validated answer_development to Groq schema, prompt and evaluation; keep three language bands.
- [x] Replace the fourth card and remove obsolete UI copy, with legacy-feedback fallback.
- [x] Update fixtures, browser checks and documentation.
- [x] Run full Python/Node and Chrome checks with fake provider data and temporary history.
- [x] Obtain fresh code review and record results.

## Ruling
The previous pending Azure/free-provider choice is superseded by the user's explicit request to remove Pronunciation. No provider integration is pending for this change.

## Verification (2026-11-27)
- 81 Python unit/API/codec/history tests passed with temporary SQLite databases.
- 18 Node browser-logic tests passed.
- Real headless Chrome IELTS desktop/mobile checks passed, including the fourth development card, expanded exact evidence quote, original transcript and absence of the removed label in feedback.
- Chrome synthetic microphone/codec/retry checks passed with no JavaScript errors; Groq was mocked, no real recordings or keys used.
- No new provider, SDK or key was added, and no data migration or user-server restart was performed.

## Final review
- Fresh review identified an ungrounded-starter loophole and generic historic-feedback fallback. Both were reproduced with failing tests and fixed.
- Starters are restricted to a fixed set of generic incomplete scaffolds in validation, schema and prompt. Valid evidence alone cannot authorize invented personal details.
- Accepted historic feedback uses its specific saved priority before generic relevance guidance; rejected answers retain relevance-first guidance.
- Final full suites: 81 Python and 18 Node tests passed. Chrome IELTS desktop/mobile recheck passed with zero JavaScript errors. Re-review confirmed no Important issues remain.
