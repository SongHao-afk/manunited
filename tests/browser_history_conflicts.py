"""Real IndexedDB conflict handling and delayed startup history restoration."""
import json
import socket
import tempfile
import threading
import time
from pathlib import Path
import uvicorn
from playwright.sync_api import sync_playwright
from app.public import create_app
from app.config import Settings


def main():
    with tempfile.TemporaryDirectory() as temp,socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close()
        app=create_app(Settings(data_dir=Path(temp),llm_provider='none',stt_provider='none'))
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='warning'))
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        while not server.started:time.sleep(.03)
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='chrome',headless=True)
                context=browser.new_context();page=context.new_page();url=f'http://127.0.0.1:{port}'
                page.goto(url);page.wait_for_function('state.question && state.config')
                result=page.evaluate("""async()=>{
                  const original={id:'concurrent',created_at:'2026-11-28T00:00:00Z',
                    question_id:state.question.id,part:1,topic:'Home',prompt:state.question.prompt,
                    transcript:'My original answer',metrics:{word_count:4,practice_tips:[]}};
                  const saved=await historyStore.save(original);
                  const newer=await historyStore.save({...saved,transcript:'A newer answer'},saved.revision);
                  let conflict=false;
                  try {await historyStore.save({...saved,transcript:'Stale edit'},saved.revision);}catch(_){conflict=true;}
                  const kept=(await historyStore.list())[0];
                  await historyStore.remove(newer.id);
                  let deleted=false;
                  try {await historyStore.save({...newer,transcript:'Resurrected'},newer.revision);}catch(_){deleted=true;}
                  const absent=(await historyStore.list()).length===0;
                  const again=await historyStore.save({...original,id:'clear-case'});
                  await historyStore.clear();
                  let cleared=false;
                  try {await historyStore.save(again,again.revision);}catch(_){cleared=true;}
                  return {conflict,deleted,absent,cleared,kept:kept.transcript,remaining:(await historyStore.list()).length};
                }""")
                assert result==dict(conflict=True,deleted=True,absent=True,cleared=True,kept='A newer answer',remaining=0),result
                question=context.request.get(url+'/api/questions?part=2').json()['questions'][0]
                page.evaluate("""async q=>await historyStore.save({id:'restored-part2',
                  created_at:new Date().toISOString(),question_id:q.id,part:q.part,topic:q.topic,prompt:q.prompt,
                  transcript:'A saved answer from another session.',metrics:{question_snapshot:q,word_count:7,practice_tips:[]}})""",question)
                # Hold the config response so History can open before startup finishes.
                pending=[];cold=context.new_page();cold.route('**/api/config',lambda route:pending.append(route))
                cold.goto(url,wait_until='domcontentloaded');cold.locator('[data-page="history"]').click()
                cold.wait_for_selector('.history-item');cold.locator('.history-open').click()
                assert cold.locator('#questionTitle').inner_text()==question['prompt']
                assert cold.locator('#resultPanel').is_visible()
                settings=context.request.get(url+'/api/config').json()
                assert pending
                pending[0].fulfill(json=settings)
                cold.wait_for_function('state.config !== null');cold.wait_for_timeout(350)
                assert cold.locator('#questionTitle').inner_text()==question['prompt']
                assert cold.locator('#resultPanel').is_visible()
                assert cold.locator('[data-mode="2"]').get_attribute('aria-pressed')=='true'
                # Another tab deletes the saved answer while this one displays it.
                page.evaluate('async()=>await historyStore.clear()')
                cold.evaluate("window.dispatchEvent(new Event('focus'))")
                cold.wait_for_function("document.getElementById('localSaveStatus').textContent.includes('feedback in this tab is not saved')",timeout=3000)
                browser.close();print(json.dumps({'conditional_updates':result,'late_startup_keeps_history':True,'focus_refreshes_deleted_status':True},indent=2))
        finally:
            server.should_exit=True;thread.join(timeout=5)

if __name__=='__main__':main()
