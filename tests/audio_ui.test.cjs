const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function harness(extra = {}) {
  const elements = new Map();
  const element = () => ({value:'', hidden:false, disabled:false, textContent:'',children:[],
    classList:{add(){},remove(){},toggle(){}},style:{},
    focus(){}, scrollIntoView(){}, removeAttribute(){},setAttribute(){},
    replaceChildren(...nodes){this.children=nodes},append(...nodes){this.children.push(...nodes)},getContext(){return {clearRect(){},fillRect(){}}}});
  const sandbox = {Blob, FormData, URL, Uint8Array, Float32Array, DataView, ArrayBuffer,
    setTimeout,clearTimeout,setInterval,clearInterval,performance, console,AbortController,
    document:{getElementById(id){if(!elements.has(id))elements.set(id,element());return elements.get(id);},
      createElement:element,createTextNode:text=>({textContent:text}),
      querySelector:element,querySelectorAll(){return []},addEventListener(){}},
    navigator:{},window:{},...extra};
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync('web/app.js','utf8') + `
    globalThis.subject = {state, submitAttempt, nextQuestion, changeMode, startPreparation,
      finishPreparation, startRecording, finishRecording, onRecordClick, showQuestion, discardAnswer, openReview, PCMRecorder, recorderMimeType, pcmToWav, api, renderAttempt};
    renderAttempt = () => {};
  `, sandbox);
  return {sandbox, api:sandbox.subject, get:id=>sandbox.document.getElementById(id)};
}

test('prefer Opus and choose MP4 or PCM fallback by actual support', () => {
  for (const [supported,want] of [['audio/webm;codecs=opus','audio/webm;codecs=opus'],
    ['audio/ogg;codecs=opus','audio/ogg;codecs=opus'],['audio/mp4','audio/mp4'],['','']]) {
    const h=harness({MediaRecorder:{isTypeSupported:m=>m===supported}});
    assert.equal(h.api.recorderMimeType(),want);
  }
  assert.equal(harness().api.recorderMimeType(),'');
});

test('failed evaluation retains the recording and transcript; retry sends only text', async () => {
  const requests=[];let reject, evaluations=0;
  const h=harness({fetch:async(path,options)=>{
    requests.push({path,body:options.body});
    if(path==='/api/transcribe')return {ok:true,json:async()=>({
      transcript:'I enjoy studying science because it helps me solve real problems.',
      transcription_source:'groq_whisper',duration_seconds:4,audio_metrics:null})};
    if(path==='/api/evaluate'){
      evaluations++;
      if(evaluations===1)return new Promise((_,r)=>{reject=r});
      const body=JSON.parse(options.body);
      return {ok:true,json:async()=>({id:'result',transcript:body.transcript,
        metrics:{word_count:12,practice_tips:[]},evaluation:{assessment_status:'scored'}})};
    }
    throw new Error('Unexpected route '+path);
  }});
  const s=h.api.state;
  s.question={id:'p1-study-1',part:1};s.answerQuestion={...s.question};
  s.config={stt_provider:'groq',cloud_stt_available:true,max_audio_bytes:4194304};
  s.phase='review';s.audioBlob=new Blob(['speech'],{type:'audio/webm'});
  const recording=s.audioBlob;
  const pending=h.api.submitAttempt();
  await new Promise(resolve=>setImmediate(resolve));
  await h.api.submitAttempt();
  assert.equal(requests.length,2);
  assert.equal(h.get('evaluateButton').disabled,true);
  reject(new TypeError('network down'));await pending;
  assert.equal(s.audioBlob,recording);
  assert.match(h.get('transcriptInput').value,/studying science/);
  assert.equal(s.phase,'review');
  await h.api.submitAttempt();
  assert.equal(requests.filter(item=>item.path==='/api/transcribe').length,1);
  const bodies=requests.filter(item=>item.path==='/api/evaluate').map(item=>JSON.parse(item.body));
  assert.equal(bodies.length,2);
  assert.equal(bodies[1].question_id,'p1-study-1');
  assert.match(bodies[1].transcript,/studying science/);
  assert.equal('audio' in bodies[1],false);
});

test('MediaRecorder stop waits for its final data before releasing microphone', async () => {
  const h=harness();let trackStopped=false;
  const recorder=new h.api.PCMRecorder({});
  recorder.live=true;recorder.startedAt=performance.now()-120000;
  recorder.stream={getTracks:()=>[{stop(){trackStopped=true}}]};
  recorder.mediaChunks=[new Blob(['first'])];recorder.levelCount=1;
  recorder.levelSquares=.01;recorder.levelPeak=.1;
  recorder.mediaRecorder={mimeType:'audio/webm;codecs=opus',state:'recording',stop(){
    setTimeout(()=>{
      assert.equal(trackStopped,false);
      recorder.mediaChunks.push(new Blob(['-last']));
      this.onstop();
    },5);
  }};
  const result=await recorder.stop();
  assert.equal(await result.blob.text(),'first-last');
  assert.equal(trackStopped,true);
  assert.ok(result.duration>=120);
});

test('Part 2 preparation starts no microphone and reserves the 120 second speaking turn', () => {
  const h=harness();h.api.state.question={id:'p2-tech-1',part:2};
  h.api.startPreparation();
  assert.equal(h.api.state.phase,'preparing');
  assert.equal(h.api.state.recording,null);
  h.api.finishPreparation();
  assert.equal(h.get('clock').textContent,'02:00');
  assert.equal(h.api.state.answerSeconds,0);
});

test('discard cannot clear a recording while its last chunks are being prepared', () => {
  const h=harness(); const blob=new Blob(['retained']);
  h.api.state.audioBlob=blob;h.api.state.phase='processing';
  h.api.discardAnswer();
  assert.equal(h.api.state.audioBlob,blob);
});

test('a stalled browser request is aborted and reports a timeout', async () => {
  const h=harness({fetch:(_,options)=>new Promise((resolve,reject)=>{
    options.signal.addEventListener('abort',()=>reject(new Error('aborted')));
  })});
  await assert.rejects(h.api.api('/attempts',{timeoutMs:5}),/timed out/i);
});

test('Type answer cannot bypass the pending microphone permission question lock', () => {
  const h=harness();h.api.state.phase='starting';
  h.api.state.question={id:'original',part:1};
  h.api.openReview(true);
  assert.equal(h.api.state.phase,'starting');
  h.api.discardAnswer();
  assert.equal(h.api.state.phase,'starting');
});

test('background-tab meter silence cannot veto a compressed recording', async () => {
  const calls=[];
  const h=harness({fetch:async(path)=>{calls.push(path);return {ok:true,json:async()=>({
    id:'background',transcript:'Real recorded speech',evaluation:{assessment_status:'scored'}})}}});
  const s=h.api.state;
  s.question={id:'p1-study-1',part:1};s.config={cloud_stt_available:true};
  s.audioBlob=new Blob(['real speech'],{type:'audio/webm'});
  s.audioQuality={silent:true,visualOnly:true};s.phase='review';
  await h.api.submitAttempt();
  assert.deepEqual(calls,['/api/transcribe','/api/evaluate']);
});

test('Part 2 records a full 120 seconds and auto-finishes even without UI interval ticks', async () => {
  for (const part of [2, '2']) {
    let now=0, next=0, stopped=0;
    const timeouts=new Map();
    const h=harness({performance:{now:()=>now},
      setInterval:()=>++next,clearInterval(){},
      setTimeout:(callback,delay)=>{const id=++next;timeouts.set(id,{callback,at:now+delay});return id;},
      clearTimeout:id=>timeouts.delete(id)});
    h.api.PCMRecorder.prototype.start=async function(){this.startedAt=now;};
    h.api.PCMRecorder.prototype.stop=async function(){stopped++;return {
      blob:new Blob(['first words ... final words'],{type:'audio/webm'}),
      duration:(now-this.startedAt)/1000,quality:{silent:false}};};
    h.api.state.question={id:'p2-tech-1',part};h.api.state.prepDone=true;
    h.api.state.config={cloud_stt_available:true};
    await h.api.startRecording();
    const tick=async elapsed=>{
      now=elapsed;
      for(const [id,timer] of [...timeouts])if(timer.at<=now){timeouts.delete(id);timer.callback();}
      await Promise.resolve();await Promise.resolve();
    };
    assert.equal(h.get('clock').textContent,'02:00');
    await tick(60000);
    assert.equal(h.api.state.phase,'recording');
    assert.equal(stopped,0);
    await tick(120000);
    assert.equal(stopped,1);
    assert.equal(h.api.state.phase,'review');
    assert.equal(h.api.state.answerSeconds,120);
    assert.equal(await h.api.state.audioBlob.text(),'first words ... final words');
    assert.equal(h.get('clock').textContent,'00:00');
    assert.match(h.get('recorderDescription').textContent,/automatically/i);
  }
});

test('an off-topic answer displays its low practice band and verified correction', () => {
  const h=harness();
  h.api.renderAttempt({prompt:'Why is cooking important?',metrics:{word_count:25,practice_tips:[]},
    evaluation:{assessment_status:'off_topic',scoring_eligible:false,task_band:2.5,
      question_relevance:{status:'off_topic',reason:'Answer discusses games instead of cooking.'},
      corrections:[{type:'relevance',quote:'I play games',correction:'Answer whether cooking matters.',explanation:'This does not address cooking.'}],
      priorities:['Answer the original question.']}});
  assert.equal(h.get('overallBand').textContent,2.5);
  assert.match(h.get('scoreLabel').textContent,/PRACTICE/);
  assert.equal(h.get('correctionsPanel').hidden,false);
  assert.equal(h.get('correctionsList').children.length,1);
});

test('first Part 2 Start speaking click records for 120 seconds instead of starting preparation', async () => {
  const h=harness({setInterval:()=>1,clearInterval(){},setTimeout:()=>2,clearTimeout(){}});
  h.api.state.mode='2';h.api.state.config={};
  h.api.showQuestion({id:'q3-p2-01',part:2,topic:'People',prompt:'Describe a person.'});
  h.api.PCMRecorder.prototype.start=async function(){this.startedAt=performance.now()};
  assert.equal(h.get('recordButtonText').textContent,'Start speaking');
  await h.api.onRecordClick();
  assert.equal(h.api.state.phase,'recording');
  assert.equal(h.get('clock').textContent,'02:00');
  assert.equal(h.api.state.recording.maxSeconds,120);
});

test('optional preparation can be skipped with one Start speaking click', async () => {
  const h=harness({setInterval:()=>1,clearInterval(){},setTimeout:()=>2,clearTimeout(){}});
  h.api.state.question={id:'q3-p2-01',part:2};
  h.api.startPreparation();
  h.api.PCMRecorder.prototype.start=async function(){this.startedAt=performance.now()};
  await h.api.onRecordClick();
  assert.equal(h.api.state.phase,'recording');
  assert.equal(h.get('clock').textContent,'02:00');
});

test('finishing a recording shows its words before requesting feedback', async () => {
  const calls=[];
  const h=harness({fetch:async(path,options)=>{
    calls.push({path,form:options.body});
    return {ok:true,json:async()=>({transcript:'I learnt to be polite from my parents.',
      transcription_source:'groq_whisper',duration_seconds:4})};
  }});
  const s=h.api.state;
  s.question={id:'p1-study-1',part:1};s.answerQuestion={...s.question};
  s.config={stt_provider:'groq',cloud_stt_available:true};s.phase='recording';
  h.get('autoTranscriptConsent').checked=true;
  const blob=new Blob(['recorded speech'],{type:'audio/webm'});
  s.recording={stop:async()=>({blob,duration:4,quality:{silent:false,visualOnly:true}})};
  await h.api.finishRecording();
  try {
    assert.equal(h.get('transcriptInput').value,'I learnt to be polite from my parents.');
    assert.equal(h.get('reviewPanel').hidden,false);
    assert.equal(s.phase,'review');
    assert.equal(s.busy,false);
    assert.equal(calls.length,1);
    assert.equal(calls[0].path,'/api/transcribe');
    assert.equal(calls[0].form.get('allow_cloud_audio'),'true');
    assert.equal(s.lastAttempt,null);
  } finally {if(s.audioUrl)URL.revokeObjectURL(s.audioUrl);}
});

test('failed automatic transcription keeps audio and enables a retry', async () => {
  const h=harness({fetch:async()=>{throw new TypeError('connection dropped')}});
  const s=h.api.state;
  s.question={id:'p1-study-1',part:1};s.answerQuestion={...s.question};
  s.config={stt_provider:'groq',cloud_stt_available:true};s.phase='recording';
  h.get('autoTranscriptConsent').checked=true;
  const blob=new Blob(['speech'],{type:'audio/webm'});
  s.recording={stop:async()=>({blob,duration:4,quality:{silent:false,visualOnly:true}})};
  await h.api.finishRecording();
  try {
    assert.equal(s.audioBlob,blob);
    assert.equal(s.phase,'review');
    assert.equal(s.busy,false);
    assert.equal(h.get('transcribeButton').hidden,false);
    assert.match(h.get('transcriptHint').textContent,/retry|Retry/);
    assert.equal(h.get('transcriptInput').readOnly,false);
  } finally {if(s.audioUrl)URL.revokeObjectURL(s.audioUrl);}
});

test('results show the original transcript even if feedback failed, as text', () => {
  const h=harness();
  const transcript='I said <script>alert("example")</script> in my answer.';
  h.api.renderAttempt({id:'saved',prompt:'What do you study?',transcript,
    evaluation:null,metrics:{word_count:9,practice_tips:[]},ai_error:'Feedback unavailable'});
  assert.equal(h.get('resultTranscript').textContent,transcript);
  assert.equal(h.get('resultTranscriptPanel').hidden,false);
});

test('finishing without cloud opt-in offers a button and does not upload audio', async () => {
  let calls=0;
  const h=harness({fetch:async()=>{calls++;throw new Error('must not upload')}});
  const s=h.api.state;
  s.question={id:'p1-study-1',part:1};s.answerQuestion={...s.question};
  s.config={stt_provider:'groq',cloud_stt_available:true};s.phase='recording';
  h.get('autoTranscriptConsent').checked=false;
  s.recording={stop:async()=>({blob:new Blob(['speech'],{type:'audio/webm'}),
    duration:4,quality:{silent:false,visualOnly:true}})};
  await h.api.finishRecording();
  try {
    assert.equal(calls,0);
    assert.equal(h.get('transcribeButton').hidden,false);
    assert.equal(s.phase,'review');
  } finally {if(s.audioUrl)URL.revokeObjectURL(s.audioUrl);}
});


test('answer development replaces pronunciation with a useful next step and verified evidence', () => {
  const h=harness();
  h.api.renderAttempt({id:'saved',prompt:'What do you study?',transcript:'I study English every day.',
    metrics:{word_count:5,practice_tips:[]},
    evaluation:{assessment_status:'scored',scoring_eligible:true,language_estimate_band:6,
      criteria:{},answer_development:{status:'needs_example',
        reason:'A reason is present but a specific event would make the answer clearer.',
        evidence_quote:'I study English every day',
        next_step:'Describe one time you used English to solve a real problem.',
        sentence_starter:'For example, last week, ...'}}});
  const cards=h.get('criteriaGrid').children;
  assert.equal(cards.length,4);
  assert.equal(cards.some(card=>card.children[0].textContent==='Pronunciation'),false);
  const card=cards.find(item=>item.children[0].textContent==='Answer development');
  assert.ok(card);
  assert.equal(card.children[1].textContent,'Add an example');
  assert.equal(card.children[2].textContent,'Describe one time you used English to solve a real problem.');
  assert.equal(card.children.some(item=>item.className==='criterion-band'),false);
  const details=card.children.find(item=>item.className==='development-explanation');
  assert.equal(details.children.find(item=>item.className==='development-evidence').textContent,
    'I study English every day');
});

test('older feedback gets an actionable development card without obsolete pronunciation', () => {
  const h=harness();
  h.api.renderAttempt({prompt:'What do you study?',transcript:'I study engineering.',
    metrics:{word_count:3,practice_tips:[]},
    evaluation:{assessment_status:'scored',scoring_eligible:true,language_estimate_band:6,
      criteria:{pronunciation:{band:null}},question_relevance:{next_step:'Answer the question directly.'},
      priorities:['Add a real example from your studies.']}});
  const cards=h.get('criteriaGrid').children;
  assert.equal(cards.length,4);
  const card=cards.find(item=>item.children[0].textContent==='Answer development');
  assert.ok(card);
  assert.equal(card.children[2].textContent,'Add a real example from your studies.');
});
