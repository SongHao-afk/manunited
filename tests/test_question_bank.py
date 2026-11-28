import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from app.config import Settings
from app.db import Database
from app.main import create_app
from app.coach import AIUnavailable
from unittest.mock import patch


class ExtractionTests(unittest.TestCase):
    def test_wrapped_bullets_and_cross_page_cue_cards_keep_source_and_group(self):
        from app.question_bank import extract_pages
        pages=['1. Study\n Where do you\nstudy?\n1. Describe a person\nwho helped you\nYou should say:\n Who it is',
               'Kho tài liệu tự học IELTS  Khoá học IELTS Online\n How they helped\nAnd explain why it mattered\nPart 3:\n Why do people\nhelp others?']
        result=extract_pages(pages,'source.pdf','abc')
        questions=result['questions']
        self.assertEqual([q['part'] for q in questions],[1,2,3])
        self.assertEqual(questions[0]['prompt'],'Where do you study?')
        self.assertEqual(questions[1]['prompt'],'Describe a person who helped you')
        self.assertEqual(questions[1]['cues'],['Who it is','How they helped','And explain why it mattered'])
        self.assertEqual(questions[2]['prompt'],'Why do people help others?')
        self.assertEqual(questions[1]['group_id'],questions[2]['group_id'])
        self.assertEqual(questions[2]['source_page'],2)

    def test_installed_bank_replaces_active_sample_questions_and_import_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            settings=Settings(data_dir=Path(directory),stt_provider='none')
            for _ in range(2):
                with TestClient(create_app(settings)) as client:
                    bank=client.get('/api/questions').json()
                    self.assertEqual(bank['total'],571)
                    self.assertTrue(all(q.get('source_file','').endswith('.pdf') for q in bank['questions']))
                    self.assertFalse(any(q['id']=='p1-study-1' for q in bank['questions']))
                    self.assertEqual(len({q['id'] for q in bank['questions']}),bank['total'])
                    mock=client.get('/api/mock?seed=7').json()['questions']
                    self.assertEqual([q['part'] for q in mock],[1]*5+[2]+[3]*4)
                    self.assertTrue(all(q['group_id']==mock[5]['group_id'] for q in mock[6:]))
                    self.assertNotIn(mock[5]['group_id'],['q3-card-64','q3-card-65'])

    def test_actual_pdf_bank_has_complete_cards_and_no_footer_questions(self):
        from app.question_bank import load_bank
        bank=load_bank()
        cards=[q for q in bank['questions'] if q['part']==2]
        self.assertEqual(len(cards),65)
        self.assertEqual(len({q['topic'] for q in bank['questions'] if q['part']==1}),47)
        self.assertTrue(all(len(q['cues'])>=4 for q in cards if q['id']!='q3-p2-31'))
        self.assertEqual(len(next(q for q in cards if q['id']=='q3-p2-31')['cues']),3)
        self.assertTrue(all('Kho tài liệu' not in q['prompt'] and '[UPDATE]' not in q['prompt'] for q in bank['questions']))
        self.assertTrue(bank['warnings'])

    def test_question_bank_update_keeps_history_and_retries_original_prompt(self):
        from app.question_bank import load_bank
        with tempfile.TemporaryDirectory() as directory:
            settings=Settings(data_dir=Path(directory),groq_api_key='mock-key')
            with TestClient(create_app(settings)) as client:
                original=client.get('/api/questions?part=2').json()['questions'][0]
                with patch('app.main.evaluate',side_effect=AIUnavailable('retry later')):
                    saved=client.post('/api/attempts',data={'question_id':original['id'],
                        'transcript':'I live in a small city with my family and enjoy its peaceful surroundings.'}).json()
                database=Database(Path(directory)/'practice.db')
                bank=load_bank()
                revised=next(q for q in bank['questions'] if q['id']==original['id'])
                revised['prompt']='A changed question for a future bank revision?'
                revised['cues']=['Changed cue points must not affect old recordings.']
                database.install_question_bank(bank)
                self.assertEqual(database.get(saved['id'])['prompt'],original['prompt'])
                seen=[]
                def evaluate(question,*args):
                    seen.append((question.prompt,list(question.cues)))
                    raise AIUnavailable('provider mocked')
                with patch('app.main.evaluate',side_effect=evaluate):
                    client.post('/api/attempts/'+saved['id']+'/retry-feedback')
                self.assertEqual(seen,[(original['prompt'],original['cues'])])
                self.assertEqual(client.get('/api/stats').json()['total_attempts'],1)
