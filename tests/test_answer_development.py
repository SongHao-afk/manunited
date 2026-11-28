"""Answer development uses verified transcript evidence and never adds a band."""
import unittest
from app.coach import validate_evaluation, _evaluation_schema
from app.questions import BY_ID
from tests.test_core import raw_evaluation


class AnswerDevelopmentTests(unittest.TestCase):
    def setUp(self):
        self.question = BY_ID['p1-study-1']
        self.transcript = 'I enjoy studying engineering because it helps me solve real problems and understand how systems work.'
        self.raw = raw_evaluation('I enjoy studying engineering')
        self.raw['answer_development'] = {
            'status': 'needs_example',
            'reason': 'You explain your interest but have not illustrated it with a specific project.',
            'evidence_quote': 'it helps me solve real problems',
            'next_step': 'Describe one real engineering problem you solved and what happened.',
            'sentence_starter': 'For example, ...',
        }

    def test_returns_supported_question_specific_development_without_extra_band(self):
        result = validate_evaluation(self.raw, self.question, self.transcript)
        self.assertEqual(result.get('answer_development'), self.raw['answer_development'])
        self.assertEqual(set(result['criteria']), {'fluency_coherence','lexical_resource','grammar'})
        self.assertEqual(result['language_estimate_band'], 6.5)
        self.assertNotIn('band', result['answer_development'])
        self.assertNotIn('Pronunciation', result['disclaimer'])

    def test_invented_evidence_is_discarded(self):
        self.raw['answer_development']['evidence_quote'] = 'My parents taught me to be polite'
        self.raw['answer_development']['sentence_starter'] = 'My father was a doctor.'
        result = validate_evaluation(self.raw, self.question, self.transcript)
        development = result.get('answer_development', {})
        self.assertEqual(development.get('status'), 'not_assessed')
        self.assertEqual(development.get('evidence_quote'), '')
        self.assertEqual(development.get('sentence_starter'), '')
        self.assertIn(self.question.prompt, development.get('next_step', ''))

    def test_off_topic_answer_cannot_get_development_praise(self):
        self.raw['question_relevance']['status'] = 'off_topic'
        self.raw['question_relevance']['next_step'] = 'Explain what you actually study.'
        self.raw['answer_development']['status'] = 'well_developed'
        result = validate_evaluation(self.raw, self.question, self.transcript)
        development = result.get('answer_development', {})
        self.assertEqual(development.get('status'), 'answer_question_first')
        self.assertEqual(development.get('sentence_starter'), '')
        self.assertIn(self.question.prompt, development.get('next_step', ''))

    def test_short_answer_gets_detail_guidance_instead_of_praise(self):
        result = validate_evaluation(self.raw, self.question, 'I enjoy engineering')
        development = result.get('answer_development', {})
        self.assertEqual(development.get('status'), 'needs_detail')
        self.assertEqual(development.get('evidence_quote'), '')
        self.assertIsNone(result['language_estimate_band'])

    def test_provider_schema_requests_development_and_only_three_language_bands(self):
        schema = _evaluation_schema()
        self.assertIn('answer_development', schema['required'])
        development = schema['properties']['answer_development']
        self.assertEqual(set(development['required']),
            {'status','reason','evidence_quote','next_step','sentence_starter'})
        self.assertFalse(development['additionalProperties'])
        self.assertEqual(set(schema['properties']['criteria']['required']),
            {'fluency_coherence','lexical_resource','grammar'})

    def test_valid_quote_does_not_authorize_an_invented_biographical_starter(self):
        self.raw['answer_development']['sentence_starter'] = (
            'My father was a doctor in London and taught me engineering...')
        result = validate_evaluation(self.raw, self.question, self.transcript)
        self.assertEqual(result['answer_development']['status'], 'needs_example')
        self.assertEqual(result['answer_development']['evidence_quote'], 'it helps me solve real problems')
        self.assertEqual(result['answer_development']['sentence_starter'], '')
