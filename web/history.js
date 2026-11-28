/* Browser-only practice records. No recordings, credentials or network requests. */
(function (root) {
  'use strict';
  const copy = value => value == null ? null : JSON.parse(JSON.stringify(value));
  const score = value => typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 9;
  const average = values => values.length ? Math.round(values.reduce((a,b)=>a+b,0)/values.length*10)/10 : null;

  function snapshot(attempt) {
    if (!attempt?.id || !attempt.question_id || typeof attempt.transcript !== 'string')
      throw new Error('This result cannot be saved to practice history.');
    return copy({id:attempt.id, created_at:attempt.created_at || new Date().toISOString(),
      question_id:attempt.question_id, part:attempt.part, topic:attempt.topic, prompt:attempt.prompt,
      transcript:attempt.transcript, duration_seconds:attempt.duration_seconds || 0,
      transcription_source:attempt.transcription_source || 'manual', metrics:attempt.metrics || {},
      evaluation:attempt.evaluation || null, ai_error:attempt.ai_error || null,
      language_estimate_band:attempt.language_estimate_band ?? null,
      cloud_audio_used:!!attempt.cloud_audio_used, storage:'browser'});
  }

  function createStore(factory) {
    const message = 'Browser history is unavailable. Your current feedback is still visible; check browser storage permissions or free space.';
    function connect() {
      return new Promise((resolve,reject)=>{
        let request, settled=false;
        const fail = () => {if (!settled) {settled=true; clearTimeout(timer); reject(new Error(message));}};
        const timer=setTimeout(fail,5000);
        try {
          const database = factory || root.indexedDB;
          if (!database) {fail(); return;}
          request=database.open('ielts-speaking-practice',1);
          request.onupgradeneeded=()=>{
            if (!request.result.objectStoreNames.contains('attempts'))
              request.result.createObjectStore('attempts',{keyPath:'id'});
          };
          request.onerror=fail;
          request.onblocked=fail;
          request.onsuccess=()=>{
            if (settled) {request.result.close();return;}
            settled=true;clearTimeout(timer);
            request.result.onversionchange=()=>request.result.close();
            resolve(request.result);
          };
        } catch (_) {fail();}
      });
    }
    async function transaction(mode, action) {
      const db=await connect();
      try {
        return await new Promise((resolve,reject)=>{
          let request;
          const txn=db.transaction('attempts',mode);
          txn.oncomplete=()=>resolve(request?.result);
          txn.onabort=txn.onerror=()=>reject(new Error(message));
          try {request=action(txn.objectStore('attempts'));}
          catch (_) {txn.abort();}
        });
      } finally {db.close();}
    }
    return {
      async save(attempt, expectedRevision=null) {
        const record=snapshot(attempt);
        record.revision=root.crypto?.randomUUID?.() || Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
        const db=await connect();
        try {
          return await new Promise((resolve,reject)=>{
            let failure;
            const txn=db.transaction('attempts','readwrite');
            txn.oncomplete=()=>resolve(record);
            txn.onabort=txn.onerror=()=>reject(failure || new Error(message));
            const store=txn.objectStore('attempts');const request=store.get(record.id);
            request.onsuccess=()=>{
              const current=request.result;
              const matches=expectedRevision===null ? !current : current?.revision===expectedRevision;
              if (!matches) {
                failure=new Error('This answer was changed or deleted in another tab. Reopen the saved answer or start a new attempt; this feedback was not saved.');
                txn.abort();return;
              }
              try {store.put(record);}catch (_) {txn.abort();}
            };
          });
        } finally {db.close();}
      },
      async list() {return (await transaction('readonly',store=>store.getAll()))
        .filter(row=>row && typeof row.transcript==='string' && row.id && row.question_id)
        .sort((a,b)=>String(b.created_at).localeCompare(String(a.created_at)));},
      async remove(id) {await transaction('readwrite',store=>store.delete(id));},
      async clear() {await transaction('readwrite',store=>store.clear());},
    };
  }

  function summarize(records, now=new Date()) {
    const accepted=records.filter(row=>{
      const ev=row.evaluation;
      return ev?.assessment_status==='scored' && ev.scoring_eligible===true &&
        ev.question_relevance?.status==='on_topic' && score(ev.language_estimate_band);
    });
    const values=accepted.map(row=>row.evaluation.language_estimate_band);
    const byPart={1:0,2:0,3:0};
    for (const row of records) if (row.part in byPart) byPart[row.part]++;
    const criteria={};
    for (const name of ['fluency_coherence','lexical_resource','grammar'])
      criteria[name]=average(accepted.map(row=>row.evaluation.criteria?.[name]?.band).filter(score));
    const dayKey=date=>[date.getFullYear(),date.getMonth(),date.getDate()].join('-');
    const activity=Array.from({length:7},(_,index)=>{
      const day=new Date(now);day.setHours(0,0,0,0);day.setDate(day.getDate()-6+index);
      return {label:day.toLocaleDateString(undefined,{weekday:'short'}),
        count:records.filter(row=>dayKey(new Date(row.created_at))===dayKey(day)).length};
    });
    return {total:records.length,scored:accepted.length,average:average(values),
      best:values.length?Math.max(...values):null,
      offTopic:records.filter(row=>row.evaluation?.assessment_status==='off_topic').length,
      minutes:Math.round(records.reduce((sum,row)=>sum+(Number.isFinite(row.duration_seconds)?Math.max(0,row.duration_seconds):0),0)/60*10)/10,
      byPart,criteria,activity,
      trend:accepted.slice().sort((a,b)=>String(a.created_at).localeCompare(String(b.created_at)))
        .slice(-10).map(row=>({id:row.id,created_at:row.created_at,band:row.evaluation.language_estimate_band}))};
  }
  const api={createStore,snapshot,summarize};
  root.PracticeHistory=api;
  if (typeof module!=='undefined' && module.exports) module.exports=api;
})(globalThis);
