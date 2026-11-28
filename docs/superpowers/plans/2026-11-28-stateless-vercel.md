# Stateless Vercel Deployment Plan

> **For agentic workers:** Use superpowers:executing-plans for inline execution.

**Goal:** Prepare a Vercel-ready public speaking app: choose a question, record, transcribe, evaluate and see feedback without a database, accounts, history or progress.
**Spec:** User requests Vercel preparation only and will log in/deploy personally. Preserve the existing .env; cloud credentials use Vercel server environment variables.
**Architecture:** Add app/public.py as a database-free FastAPI entrypoint. Serve the packaged question JSON read-only. Separate multipart transcription and JSON text evaluation so each function fits the Vercel Hobby request/time limits. The browser holds only the current answer in memory; retries resubmit text, with no cross-request server state. Preserve the previous DB module/data as unused legacy files, excluded from deployment.
**Tech stack:** Existing FastAPI/HTTPX/PyAV, vanilla JS, Vercel native FastAPI integration.
**Constraints:** No real keys in source/deploy ZIP/client; local .env remains untouched. No deletion/migration of user DB. Explicit cloud-audio consent remains. Keep Answer development and the three language scores. No signup or publication performed by the agent.
**Vercel limits verified:** default body 4.5 MB and Hobby duration 300 seconds; cap audio at 4 MiB and use separate transcribe/evaluate calls.

## Tasks
- [x] Write failing stateless API and local/cloud settings tests.
- [x] Implement public API and cloud/local configuration; never import the legacy DB runtime.
- [x] Remove history/progress UI and browser persistence/polling; preserve recording/retry/feedback.
- [x] Add Vercel manifest, pyproject entrypoint, secret exclusions and env template.
- [x] Verify complete Python/Node/Chrome flow with temporary/synthetic data and validate deploy contents.
- [x] Package a sanitized deploy ZIP and concise Vietnamese deployment guide.
- [x] Fresh review and record final verification.

## Final verification
- Python: 91 tests passed, with APP_DATA_DIR isolated in a temporary directory.
- JavaScript: 18 tests passed, covering consent, transcript display, retained recording and text-only retries.
- Chrome desktop/mobile checks passed for feedback, Answer development, transcript and recording/retry flows; Groq responses were mocked and no real audio was uploaded.
- Archive smoke test imports the packaged entrypoint with SQLite connections and directory creation blocked; root/static/config/health work and history routes return 404.
- Review covered public API, config, browser flow and Vercel manifest; final archive exclusion checks cover secrets, data and legacy DB modules.
- Deploy ZIP includes run.py for the documented local startup path.
- Source preparation is complete. No Vercel build or publication performed; the user chose to log in and deploy personally.
