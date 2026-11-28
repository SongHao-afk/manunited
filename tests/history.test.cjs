const {test} = require('node:test');
const assert = require('node:assert/strict');
const history = require('../web/history.js');
function answer(id, status, band, eligible=true) {
  return {id, created_at:'2026-11-28T12:00:00Z', question_id:'q1', part:1,
    topic:'Home', prompt:'Where do you live?', transcript:'I live in a city.',
    duration_seconds:30, metrics:{word_count:20, estimated_wpm:40, audio:{pause_count:2}},
    evaluation:{assessment_status:status, scoring_eligible:eligible,
      language_estimate_band:band, task_band:status==='off_topic'?3:band,
      question_relevance:{status:status==='scored'?'on_topic':status},
      criteria:{fluency_coherence:{band:band},lexical_resource:{band:band},grammar:{band:band}}}};
}
test('history snapshot excludes audio and credentials but preserves feedback for later review',()=>{
  const result=history.snapshot({...answer('one','scored',6),
    audioBlob:new Blob(['private']),audioUrl:'blob:private',groq_api_key:'secret',
    config:{groq_api_key:'secret'}});
  assert.equal(result.transcript,'I live in a city.');
  assert.equal(result.evaluation.language_estimate_band,6);
  for(const key of ['audioBlob','audioUrl','groq_api_key','config'])assert.equal(key in result,false);
  assert.equal(result.metrics.audio.pause_count,2);
});
test('progress counts practice but averages only accepted on-topic language estimates',()=>{
  const forged=answer('bad','scored',9);forged.evaluation.question_relevance.status='off_topic';
  const stats=history.summarize([answer('a','scored',6),answer('b','scored',7),
    answer('c','off_topic',9,false),answer('d','scored',8,false),forged,
    answer('e','unclear',null,false),{...answer('f','scored',null),ai_error:'unavailable'}]);
  assert.equal(stats.total,7);assert.equal(stats.scored,2);assert.equal(stats.average,6.5);
  assert.equal(stats.best,7);assert.equal(stats.offTopic,1);assert.equal(stats.minutes,3.5);
  assert.equal(stats.byPart[1],7);assert.equal(stats.criteria.grammar,6.5);
  assert.equal(stats.trend.length,2);
});
test('empty progress has no invented score',()=>{
  const stats=history.summarize([]);
  assert.equal(stats.total,0);assert.equal(stats.average,null);assert.equal(stats.best,null);
  assert.equal(stats.scored,0);assert.deepEqual(stats.trend,[]);
});
