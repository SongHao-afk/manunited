"""Real browser IndexedDB persistence; Groq is mocked, no recording is uploaded."""
import json
import socket
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import sync_playwright
from app.public import create_app
from app.config import Settings
from app.coach import validate_evaluation
from tests.test_core import raw_evaluation


def main():
    with tempfile.TemporaryDirectory() as temp, socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
        sock.close()
        app=create_app(Settings(data_dir=Path(temp),groq_api_key='mock-only'))
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='warning'))
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        while not server.started:time.sleep(.03)
        provider_calls=[]
        def evaluator(question,transcript,*args):
            provider_calls.append(transcript)
            data=raw_evaluation('I live in a small city')
            if 'movies' in transcript:
                data['question_relevance']['status']='off_topic';data['task_band']=8
            return validate_evaluation(data,question,transcript)
        try:
            with patch('app.public.evaluate',side_effect=evaluator),sync_playwright() as pw:
                browser=pw.chromium.launch(channel='chrome',headless=True)
                context=browser.new_context(viewport={'width':1440,'height':1000})
                page=context.new_page(); errors=[];requests=[]
                page.on('pageerror',lambda err:errors.append(str(err)))
                page.on('request',lambda req:requests.append(req.url))
                url=f'http://127.0.0.1:{port}'
                page.goto(url);page.wait_for_function('state.question && state.config')
                assert page.locator('[data-page="history"]').count()==1
                assert page.locator('[data-page="insights"]').count()==1
                page.evaluate("showQuestion(state.questions.find(q=>q.id==='q3-p1-01-01'));openReview(true)")
                transcript='I live in a small city with my family. I enjoy the quiet neighbourhood because it is close to my university and I can walk there every day.'
                page.locator('#transcriptInput').fill(transcript)
                page.locator('#evaluateButton').click()
                page.wait_for_function("state.phase==='done' && !state.busy")
                page.wait_for_function('state.historyRecords.length===1')
                original=page.evaluate('state.lastAttempt.id')
                stored=page.evaluate('async()=>await historyStore.list()')
                assert stored[0]['transcript']==transcript
                assert all(key not in stored[0] for key in ('audioBlob','audioUrl','config','groq_api_key'))
                assert stored[0]['storage']=='browser'
                # Browser refresh keeps history but does not pretend audio was saved.
                page.reload();page.wait_for_function('state.question && state.config')
                page.locator('[data-mode="mock"]').click()
                page.wait_for_function("state.mode==='mock' && state.sequence.length>0")
                page.locator('[data-page="history"]').click()
                page.wait_for_selector('.history-item')
                assert page.locator('.history-item').count()==1
                page.locator('.history-open').click()
                assert page.locator('#resultTranscript').inner_text()==transcript
                assert page.locator('#questionTitle').inner_text()==stored[0]['prompt']
                assert page.locator('[data-mode="1"]').get_attribute('aria-pressed')=='true'
                assert page.locator('#resultPlayback').is_hidden()
                assert page.evaluate('state.audioBlob===null && state.audioUrl===null')
                assert len(provider_calls)==1
                # Re-evaluation replaces this answer, instead of duplicating its history.
                page.locator('#reviewAgain').click()
                assert page.evaluate("state.phase==='review'")
                edited=transcript+' For example, I walk to class with my friends.'
                page.locator('#transcriptInput').fill(edited)
                page.locator('[data-page="history"]').click()
                assert page.locator('#practicePage').is_visible()
                assert page.locator('#transcriptInput').input_value()==edited
                page.locator('#evaluateButton').click()
                page.wait_for_function("state.phase==='done' && !state.busy")
                assert page.evaluate('state.lastAttempt.id')==original
                assert page.evaluate('state.historyRecords.length')==1
                # A new off-topic attempt is recorded but excluded from language averages.
                page.evaluate('discardAnswer();openReview(true)')
                page.locator('#transcriptInput').fill('I watch movies every day because I enjoy exciting stories about friendship. My favourite films are comedies and I often watch them with my friends at night.')
                page.locator('#evaluateButton').click()
                page.wait_for_function("state.phase==='done' && !state.busy")
                page.locator('[data-page="insights"]').click()
                page.wait_for_function('document.getElementById("progressTotal").textContent==="2"')
                assert page.locator('#progressScored').inner_text()=='1'
                assert page.locator('#progressOffTopic').inner_text()=='1'
                assert page.locator('.trend-line').count()==1
                assert len(provider_calls)==3
                artifacts=Path('artifacts');artifacts.mkdir(exist_ok=True)
                page.evaluate("document.getElementById('toast').hidden=true")
                page.screenshot(path=str(artifacts/'browser-progress-desktop.png'),full_page=True)
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
                page.screenshot(path=str(artifacts/'browser-progress-mobile.png'),full_page=True)
                page.locator('[data-page="history"]').click();page.wait_for_selector('.history-item')
                page.screenshot(path=str(artifacts/'browser-history-mobile.png'),full_page=True)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
                # Same browser origin shares history; a separate profile has no records.
                other=context.new_page();other.goto(url);other.wait_for_function('state.question && state.config')
                other.locator('[data-page="history"]').click();other.wait_for_selector('.history-item')
                assert other.locator('.history-item').count()==2
                isolated=browser.new_context();new=isolated.new_page();new.goto(url)
                new.wait_for_function('state.question && state.config')
                new.locator('[data-page="history"]').click()
                new.wait_for_selector('#historyEmpty:visible')
                # Deleting a record and clearing all update the DB and progress.
                page.on('dialog',lambda dialog:dialog.accept())
                page.locator('.history-delete').first.click()
                page.wait_for_function('state.historyRecords.length===1')
                assert 'feedback in this tab is not saved' in page.locator('#localSaveStatus').inner_text().lower()
                page.locator('#clearHistory').click();page.wait_for_function('state.historyRecords.length===0')
                page.reload();page.wait_for_function('state.question && state.config')
                page.locator('[data-page="insights"]').click()
                page.wait_for_function('document.getElementById("progressTotal").textContent==="0"')
                assert page.locator('#progressAverage').inner_text()=='\u2014'
                # No saved-history API calls or external database connection.
                assert not any('/api/attempts' in req or '/api/stats' in req for req in requests)
                # Storage failure must not hide a successful current result.
                blocked=browser.new_context();blocked.add_init_script("Object.defineProperty(window,'indexedDB',{get(){throw new DOMException('blocked','SecurityError')}})")
                broken=blocked.new_page();broken.goto(url);broken.wait_for_function('state.question && state.config')
                broken.evaluate('openReview(true)');broken.locator('#transcriptInput').fill(transcript)
                broken.locator('#evaluateButton').click();broken.wait_for_function("state.phase==='done' && !state.busy")
                assert broken.locator('#resultTranscript').inner_text()==transcript
                assert broken.locator('#localSaveStatus').is_visible()
                assert 'not saved to history' in broken.locator('#localSaveStatus').inner_text().lower()
                assert not errors,errors
                browser.close()
                print(json.dumps({'indexeddb_reload':True,'history_reopen':True,'retry_replaces':True,
                    'audio_not_saved':True,'profile_isolation':True,'delete_clear':True,
                    'storage_failure_retains_result':True,'desktop_mobile':True,'javascript_errors':errors,'groq':'mocked'},indent=2))
        finally:
            server.should_exit=True;thread.join(timeout=5)

if __name__=='__main__':main()
