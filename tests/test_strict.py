"""Strict relevance policy: wrong question means NO BAND, not a low fake band."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.coach import _evaluation_schema, evaluate, validate_evaluation
from app.config import Settings
from app.db import Database
from app.main import create_app
from app.questions import BY_ID
from tests.test_core import raw_evaluation

Q = BY_ID['p1-food-3']
WRONG = ('I usually relax at home and listen to music. Sometimes I play games '
         'or work on my personal projects. It is a good way to recharge after a busy week.')
RIGHT = ('Yes, cooking is important for young people because it helps them '
         'become independent, eat healthier food and save money every day.')


def result(status: str, quote: str = '') -> dict:
    data = raw_evaluation(quote)
    data['question_relevance'] = {
        'status': status,
        'reason': ('It talks about music instead of cooking.' if status == 'off_topic'
                   else 'It directly answers whether cooking is important.'),
        'addressed': 'Relaxing and music' if status == 'off_topic' else 'Cooking and independence',
        'missing': 'A position on cooking' if status != 'on_topic' else '',
        'next_step': 'State whether cooking matters and give one reason.',
        'evidence_quote': quote,
    }
    data['strengths'] = ['Amazing grammar!', 'Excellent vocabulary!']
    data['improved_answer'] = 'I love cooking with my grandmother every Sunday.'
    data['practice_drill'] = 'Describe your entire day for two minutes.'
    for key in ('fluency_coherence', 'lexical_resource', 'grammar'):
        data['criteria'][key]['band'] = 8.5
    return data


class StrictPolicyTests(unittest.TestCase):
    def test_off_topic_is_rejected_even_if_ai_assigns_eight_point_five(self):
        ev = validate_evaluation(result('off_topic'), Q, WRONG)
        self.assertEqual(ev['assessment_status'], 'off_topic')
        self.assertFalse(ev['scoring_eligible'])
        self.assertIsNone(ev['language_estimate_band'])
        self.assertFalse(ev['strengths'])
        self.assertEqual(ev['improved_answer'], '')
        self.assertIn('OFF-TOPIC', ev['priorities'][0])
        self.assertIn(Q.prompt, ev['practice_drill'])
        for key in ('fluency_coherence', 'lexical_resource', 'grammar'):
            self.assertIsNone(ev['criteria'][key]['band'])

    def test_partial_answer_must_retry_before_a_practice_band(self):
        ev = validate_evaluation(result('partially_relevant'), Q, WRONG)
        self.assertEqual(ev['assessment_status'], 'partially_relevant')
        self.assertIsNone(ev['language_estimate_band'])
        self.assertIn('PARTIALLY RELEVANT', ev['priorities'][0])
        self.assertEqual(ev['improved_answer'], '')

    def test_unverified_answer_and_missing_status_fail_closed(self):
        for raw in (result('unclear'), {'criteria': result('on_topic')['criteria']}):
            ev = validate_evaluation(raw, Q, WRONG)
            self.assertEqual(ev['assessment_status'], 'unclear')
            self.assertIsNone(ev['language_estimate_band'])

    def test_fabricated_evidence_quote_must_not_unlock_band(self):
        ev = validate_evaluation(result('on_topic', 'I love cooking at the weekend'), Q, WRONG)
        self.assertEqual(ev['assessment_status'], 'unclear')
        self.assertIsNone(ev['language_estimate_band'])

    def test_on_topic_but_too_short_has_no_band(self):
        short_answer = 'Yes, cooking helps people.'
        ev = validate_evaluation(result('on_topic', 'cooking helps people'), Q, short_answer)
        self.assertEqual(ev['assessment_status'], 'insufficient_evidence')
        self.assertIsNone(ev['language_estimate_band'])

    def test_on_topic_with_quote_can_be_scored(self):
        ev = validate_evaluation(result('on_topic', 'cooking is important for young people'), Q, RIGHT)
        self.assertEqual(ev['assessment_status'], 'scored')
        self.assertTrue(ev['scoring_eligible'])
        self.assertEqual(ev['language_estimate_band'], 8.5)
        self.assertEqual(ev['criteria']['grammar']['band'], 8.5)
        self.assertIn(Q.prompt, ev['practice_drill'])

    def test_part_2_requires_more_evidence_than_part_1(self):
        q = BY_ID['p2-tech-1']
        ev = validate_evaluation(result('on_topic', 'a digital tool made a task easier'),
            q, 'I think a digital tool made a task easier because my computer helps me work faster.')
        self.assertEqual(ev['assessment_status'], 'insufficient_evidence')

    def test_prompt_and_schema_explicitly_require_relevance_and_quote(self):
        schema = _evaluation_schema()
        fields = schema['properties']['question_relevance']
        self.assertIn('evidence_quote', fields['required'])
        settings = Settings(data_dir=Path('/tmp'), groq_api_key='fake-key')
        with patch('app.coach._generate_json', return_value=result('off_topic')) as generate:
            ev = evaluate(Q, WRONG, settings)
        prompt = generate.call_args.args[1]
        self.assertIn(Q.prompt, prompt)
        self.assertIn('student_transcript', prompt)
        self.assertIn('OFF-TOPIC', prompt)
        self.assertIsNone(ev['language_estimate_band'])


class StrictApiAndDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.settings = Settings(data_dir=Path(self.temp.name), groq_api_key='fake-key')
        self.client = TestClient(create_app(self.settings))

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def test_off_topic_is_saved_but_never_averaged(self):
        ev = validate_evaluation(result('off_topic'), Q, WRONG)
        with patch('app.main.evaluate', return_value=ev):
            response = self.client.post('/api/attempts', data={
                'question_id': Q.id, 'transcript': WRONG, 'duration_seconds': '20',
            })
        self.assertEqual(response.status_code, 201, response.text)
        item = response.json()
        self.assertIsNone(item['language_estimate_band'])
        self.assertEqual(item['evaluation']['assessment_status'], 'off_topic')
        history = self.client.get('/api/attempts').json()['attempts']
        self.assertIsNone(history[0]['evaluation']['criteria']['grammar']['band'])
        stats = self.client.get('/api/stats').json()
        self.assertEqual(stats['off_topic_attempts'], 1)
        self.assertEqual(stats['scored_attempts'], 0)
        self.assertIsNone(stats['average_language_estimate'])
        self.assertEqual(stats['band_trend'], [])
        self.assertEqual(stats['total_attempts'], 1)

    def test_mixed_scores_only_average_accepted_answers(self):
        bad = validate_evaluation(result('off_topic'), Q, WRONG)
        good = validate_evaluation(result('on_topic', 'cooking is important for young people'), Q, RIGHT)
        with patch('app.main.evaluate', side_effect=[bad, good]):
            self.client.post('/api/attempts', data={'question_id': Q.id, 'transcript': WRONG})
            self.client.post('/api/attempts', data={'question_id': Q.id, 'transcript': RIGHT})
        stats = self.client.get('/api/stats').json()
        self.assertEqual(stats['scored_attempts'], 1)
        self.assertEqual(stats['off_topic_attempts'], 1)
        self.assertEqual(stats['average_language_estimate'], 8.5)
        self.assertEqual(len(stats['band_trend']), 1)

    def test_legacy_unverified_band_never_counts_until_regraded(self):
        db = Database(Path(self.temp.name) / 'practice.db')
        legacy = result('on_topic', 'cooking is important for young people')
        legacy.pop('question_relevance')  # Old v2.1 result format
        legacy['language_estimate_band'] = 7.5
        entry = {
            'id': 'legacy-1', 'session_id': 's', 'created_at': '2026-10-30T08:00:00+00:00',
            'question_id': Q.id, 'part': 1, 'topic': Q.topic, 'prompt': Q.prompt,
            'transcript': RIGHT, 'transcription_source': 'manual', 'duration_seconds': 18,
            'metrics': {'word_count': len(RIGHT.split())}, 'evaluation': legacy,
            'ai_error': None, 'cloud_audio_used': False,
            'estimated_band': None, 'language_estimate_band': 7.5,
        }
        db.add(entry)
        old = self.client.get('/api/attempts/legacy-1').json()
        self.assertEqual(old['evaluation']['assessment_status'], 'legacy_unverified')
        self.assertIsNone(old['language_estimate_band'])
        self.assertIsNone(old['evaluation']['criteria']['grammar']['band'])
        self.assertIsNone(self.client.get('/api/stats').json()['average_language_estimate'])
        score = validate_evaluation(result('on_topic', 'cooking is important for young people'), Q, RIGHT)
        with patch('app.main.evaluate', return_value=score):
            response = self.client.post('/api/attempts/legacy-1/retry-feedback')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/stats').json()['average_language_estimate'], 8.5)

    def test_ui_files_have_explicit_rejected_state_and_question_lock(self):
        root = Path(__file__).resolve().parents[1]
        js = (root / 'web/app.js').read_text(encoding='utf-8')
        html = (root / 'web/index.html').read_text(encoding='utf-8')
        self.assertIn('OFF TOPIC — NOT SCORED', js)
        self.assertIn('Retry the SAME question', js)
        self.assertIn('answerQuestion', js)
        self.assertIn('id="relevancePanel"', html)
