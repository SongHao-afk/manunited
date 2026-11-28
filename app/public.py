"""Database-free HTTP app for Vercel and one-answer-at-a-time practice."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
import uuid

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool

from .audio import InvalidAudio, prepare_audio, transcript_metrics
from .coach import AIUnavailable, TranscriptionUnavailable, evaluate, has_whisper, transcribe
from .config import PROJECT_ROOT, Settings, load_settings
from .question_bank import load_bank, select_mock
from .questions import BY_ID, Question

WEB_DIR = PROJECT_ROOT / 'web'
MAX_AUDIO_BYTES = 4 * 1024 * 1024


class AudioSignals(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra='ignore')
    duration_seconds: float = Field(0, ge=0, le=210)
    active_seconds: float = Field(0, ge=0, le=210)
    speech_ratio: float = Field(1, ge=0, le=1)
    pause_count: int = Field(0, ge=0, le=1000)
    clipping_percent: float = Field(0, ge=0, le=100)
    peak_dbfs: float = Field(-90, ge=-150, le=1)


class EvaluationInput(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra='forbid')
    question_id: str = Field(min_length=1, max_length=100)
    transcript: str = Field(min_length=1, max_length=10000)
    duration_seconds: float = Field(0, ge=0, le=210)
    audio_metrics: AudioSignals | None = None
    transcription_source: Literal['manual', 'groq_whisper', 'local_whisper'] = 'manual'

    @field_validator('transcript')
    @classmethod
    def require_words(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('Enter or transcribe your answer before requesting feedback.')
        return value


def provider_status(exc: Exception) -> int:
    cause = exc.__cause__ or exc
    if isinstance(cause, httpx.TimeoutException):
        return 504
    if isinstance(cause, httpx.HTTPStatusError):
        return cause.response.status_code if cause.response.status_code in (413, 429) else 502
    if isinstance(cause, httpx.NetworkError):
        return 502
    return 422


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    bank = load_bank()
    rows = bank['questions']
    by_id = {row['id']: row for row in rows}
    audio_limit = min(MAX_AUDIO_BYTES, settings.max_audio_bytes)
    application = FastAPI(title='IELTS Speaking Practice', version='3.0.0',
        description='Record, review your transcript and get Groq feedback. No account or server-side history; practice history stays in your browser.')

    @application.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # Do not echo transcripts, secrets or non-finite input into error JSON.
        details = [{key: error[key] for key in ('type', 'loc', 'msg')} for error in exc.errors()]
        return JSONResponse(status_code=422, content={'detail': details})

    def find_question(identifier: str) -> Question:
        row = by_id.get(identifier)
        if row:
            return Question(row['id'], row['part'], row['topic'], row['prompt'], tuple(row['cues']))
        if identifier in BY_ID:
            return BY_ID[identifier]
        raise HTTPException(404, 'Invalid question ID.')

    @application.middleware('http')
    async def response_cache_policy(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        elif request.url.path == '/':
            response.headers['Cache-Control'] = 'no-cache'
        return response

    @application.get('/api/health')
    def health():
        return {'ok': True, 'version': '3.0.0', 'storage': 'none'}

    @application.get('/api/config')
    def config():
        local = settings.stt_provider in ('auto', 'whisper') and has_whisper()
        return {
            'ai_enabled': settings.ai_enabled, 'llm_provider': settings.llm_provider,
            'local_stt_available': local, 'cloud_stt_available': settings.cloud_stt_available,
            'stt_provider': settings.stt_provider, 'stt_available': local or settings.cloud_stt_available,
            'model': settings.groq_model if settings.ai_enabled else None,
            'stt_model': settings.groq_stt_model if settings.cloud_stt_available else None,
            'audio_storage': False, 'history_storage': False, 'max_audio_bytes': audio_limit,
            'strict_relevance_gate': True, 'question_count': len(rows),
            'question_bank': {key: value for key, value in bank.items() if key != 'questions'},
            'disclaimer': 'The server does not save recordings or answers. Practice history is stored in your browser.',
        }

    @application.get('/api/questions')
    def questions(part: int | None = Query(None, ge=1, le=3), topic: str | None = None):
        part_rows = [row for row in rows if part is None or row['part'] == part]
        selected = [row for row in part_rows if topic is None or row['topic'] == topic]
        return {'questions': selected, 'total': len(selected),
                'topics': sorted({row['topic'] for row in part_rows})}

    @application.get('/api/mock')
    def mock(seed: int | None = None):
        return {'questions': select_mock(rows, seed), 'note': '5 Part 1, 1 cue card, 4 linked Part 3 questions.'}

    @application.post('/api/transcribe')
    async def preview_transcript(
        question_id: str = Form(...),
        allow_cloud_audio: bool = Form(False),
        audio: UploadFile = File(...),
    ):
        question = find_question(question_id)
        try:
            raw = await audio.read(audio_limit + 1)
        finally:
            await audio.close()
        if len(raw) > audio_limit:
            raise HTTPException(413, 'Recording exceeds the 4 MiB upload limit. Record again using a supported compressed format.')
        try:
            prepared = await run_in_threadpool(prepare_audio, raw, audio.content_type or '',
                max_duration_seconds=120 if question.part == 2 else None)
        except InvalidAudio as exc:
            raise HTTPException(422, str(exc)) from exc
        signals = prepared.metrics
        if signals['active_seconds'] < .2 or signals['speech_ratio'] < .02:
            raise HTTPException(422, 'The recording appears silent. Check your microphone and record again.')
        provider_audio = prepared.pcm_wav if settings.stt_provider == 'whisper' else prepared.data
        try:
            words, source = await run_in_threadpool(transcribe, provider_audio, settings, allow_cloud_audio)
        except (AIUnavailable, TranscriptionUnavailable) as exc:
            raise HTTPException(provider_status(exc), str(exc)) from exc
        if not words.strip() or len(words) > 10000:
            raise HTTPException(422, 'No usable transcript was returned (maximum 10,000 characters).')
        return {'transcript': words, 'transcription_source': source,
                'duration_seconds': signals['duration_seconds'], 'audio_metrics': signals}

    @application.post('/api/evaluate')
    async def evaluate_answer(answer: EvaluationInput):
        question = find_question(answer.question_id)
        audio = answer.audio_metrics.model_dump() if answer.audio_metrics is not None else None
        duration = answer.duration_seconds
        if audio and audio['duration_seconds'] > 0:
            duration = audio['duration_seconds']
        metrics = transcript_metrics(answer.transcript, duration, audio)
        metrics['question_snapshot'] = question.serialize()
        assessment = None
        error = None
        if settings.ai_enabled:
            try:
                assessment = await run_in_threadpool(
                    evaluate, question, answer.transcript, settings, audio)
            except AIUnavailable as exc:
                error = str(exc)
        else:
            error = 'AI is not configured. Set GROQ_API_KEY on the server.'
        return {
            'id': str(uuid.uuid4()), 'created_at': datetime.now(timezone.utc).isoformat(),
            'question_id': question.id, 'part': question.part, 'topic': question.topic,
            'prompt': question.prompt, 'transcript': answer.transcript,
            'transcription_source': answer.transcription_source,
            'duration_seconds': round(duration, 2), 'metrics': metrics,
            'evaluation': assessment, 'ai_error': error, 'storage': 'none',
            'cloud_audio_used': answer.transcription_source == 'groq_whisper',
            'estimated_band': None,
            'language_estimate_band': assessment['language_estimate_band'] if assessment else None,
        }

    @application.get('/', include_in_schema=False)
    def index():
        return FileResponse(WEB_DIR / 'index.html', headers={'Cache-Control': 'no-cache'})

    application.mount('/static', StaticFiles(directory=WEB_DIR), name='static')
    return application


app = create_app()
