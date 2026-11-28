import unittest
from app.coach import validate_evaluation, _evaluation_schema
from app.questions import BY_ID
from tests.test_core import raw_evaluation


class CoachingTests(unittest.TestCase):
    def test_off_topic_and_partial_task_bands_are_capped_without_language_credit(self):
        transcript='I enjoy watching movies every night because they help me relax after a long day at work.'
        for status, cap in [('off_topic',3.),('partially_relevant',4.5)]:
            raw=raw_evaluation()
            raw['task_band']=8.5
            raw['question_relevance']['status']=status
            ev=validate_evaluation(raw,BY_ID['p1-food-3'],transcript)
            self.assertEqual(ev.get('task_band'),cap)
            self.assertIsNone(ev['language_estimate_band'])
            self.assertNotIn('pronunciation', ev['criteria'])
            self.assertTrue(ev.get('task_band_capped'))

    def test_unclear_short_or_missing_model_task_score_is_not_invented(self):
        raw=raw_evaluation('Yes cooking')
        raw['task_band']=8
        ev=validate_evaluation(raw,BY_ID['p1-food-3'],'Yes cooking')
        self.assertIsNone(ev.get('task_band'))
        raw['question_relevance']['status']='unclear'
        self.assertIsNone(validate_evaluation(raw,BY_ID['p1-food-3'],'Yes cooking').get('task_band'))

    def test_only_exact_quoted_errors_with_specific_corrections_are_displayed(self):
        text='I study English every day because I wants to improve my skills and apply to a university abroad.'
        raw=raw_evaluation('I study English every day')
        raw['task_band']=6
        raw['corrections']=[
            {'type':'grammar','quote':'I wants','correction':'I want','explanation':'Use the base verb with I.'},
            {'type':'grammar','quote':'I goes','correction':'I go','explanation':'Invented error.'},
            {'type':'vocabulary','quote':'English','correction':'English','explanation':'No change.'}]
        ev=validate_evaluation(raw,BY_ID['p1-study-1'],text)
        self.assertEqual(ev.get('corrections'),[raw['corrections'][0]])
        self.assertEqual(ev.get('task_band'),6)

    def test_schema_requires_strict_task_band_and_structured_corrections(self):
        schema=_evaluation_schema()
        self.assertIn('task_band',schema['required'])
        self.assertIn('corrections',schema['required'])
        self.assertEqual(schema['properties']['corrections']['items']['additionalProperties'],False)
