"""Real Chromium UI checks with mock coaching and browser history."""
import json
import socket
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import sync_playwright
from app.config import Settings
from app.public import create_app
from app.coach import validate_evaluation
from tests.test_core import raw_evaluation


def main():
    artifacts=Path('artifacts')
    artifacts.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        application=create_app(Settings(data_dir=Path(directory),groq_api_key='mock-only'))
        server=uvicorn.Server(uvicorn.Config(application,host='127.0.0.1',port=port,log_level='warning'))
        thread=threading.Thread(target=server.run,daemon=True)
        thread.start()
        while not server.started:
            time.sleep(.03)
        def evaluator(question,transcript,*args):
            data=raw_evaluation('I live in a small city')
            data['task_band']=6
            data['corrections']=[dict(type='grammar',quote='I has',correction='I have',
                explanation='Use have, not has, with the subject I.')]
            if 'movies' in transcript:
                data['question_relevance']['status']='off_topic'
                data['question_relevance']['reason']='The question asks where you live; this answer only discusses movies.'
                data['task_band']=8
            return validate_evaluation(data,question,transcript)
        try:
            with patch('app.public.evaluate',side_effect=evaluator), sync_playwright() as pw:
                browser=pw.chromium.launch(channel='chrome',headless=True)
                page=browser.new_page(viewport={'width':1440,'height':1050},device_scale_factor=1)
                errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{port}')
                page.wait_for_function('state.questions.length > 0 && state.config !== null')
                assert page.evaluate('state.config.question_count')==571
                assert 'speakly' not in page.locator('body').inner_text().lower()
                assert page.locator('#questionSource').inner_text().startswith('Q3 2026 forecast')
                page.screenshot(path=str(artifacts/'ielts-practice-desktop.png'),full_page=True)
                page.evaluate("showQuestion(state.questions.find(q=>q.id==='q3-p1-01-01')); openReview(true)")
                page.locator('#transcriptInput').fill('I live in a small city with my family. I has a quiet home and enjoy the friendly neighbourhood every day.')
                page.locator('#evaluateButton').click()
                page.wait_for_function("state.phase === 'done' && !state.busy")
                assert page.locator('#overallBand').inner_text()=='6'
                assert page.locator('#correctionsPanel').is_visible()
                assert page.locator('.development-card').is_visible()
                assert page.locator('.development-status').inner_text() == 'Add an example'
                assert page.locator('#resultTranscript').inner_text() == page.evaluate('state.lastAttempt.transcript')
                page.locator('.development-explanation summary').click()
                assert page.locator('.development-evidence').inner_text() == 'I live in a small city'
                assert 'Pronunciation' not in page.locator('#resultPanel').inner_text()
                assert 'I have' in page.locator('#correctionsList').inner_text()
                page.screenshot(path=str(artifacts/'ielts-feedback-desktop.png'),full_page=True)
                # Refresh deliberately clears the current result; history remains in browser storage.
                page.reload()
                page.wait_for_function('state.question !== null && state.config !== null')
                assert page.evaluate('state.lastAttempt === null')
                assert page.locator('#resultPanel').is_hidden()
                assert page.locator('[data-page="history"]').count()==1
                assert page.locator('[data-page="insights"]').count()==1
                page.evaluate("showQuestion(state.questions.find(q=>q.id==='q3-p1-01-01'))")
                page.evaluate('discardAnswer(); openReview(true)')
                page.locator('#transcriptInput').fill('I watch movies every night because I enjoy exciting stories and interesting characters. My favourite films are comedies about friendship.')
                page.locator('#evaluateButton').click()
                page.wait_for_function("state.phase === 'done' && !state.busy")
                assert page.locator('#overallBand').inner_text()=='3'
                assert 'OFF TOPIC' in page.locator('#relevanceStatus').inner_text()
                assert 'CAPPED' in page.locator('#relevanceStatus').inner_text()
                page.set_viewport_size({'width':390,'height':844})
                page.evaluate('discardAnswer()')
                page.screenshot(path=str(artifacts/'ielts-practice-mobile.png'),full_page=True)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                assert not errors,errors
                print(json.dumps(dict(question_count=571,grammar_correction=True,off_topic_band=3,
                    desktop=True,mobile=True,javascript_errors=errors,groq='mocked'),indent=2))
                browser.close()
        finally:
            server.should_exit=True
            thread.join(timeout=5)


if __name__=='__main__':
    main()
