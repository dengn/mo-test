import assert from 'node:assert/strict';
import { writeFileSync } from 'node:fs';
import { getTraceStore } from '../sources/promptfoo/src/tracing/store';
import { DatabaseSync } from 'node:sqlite';
import path from 'node:path';
const [phase,receipt]=process.argv.slice(2);
const store=getTraceStore(), id='1'.repeat(32), root='1'.repeat(16), child='2'.repeat(16);
async function run(){
  if(phase==='warm'){
    if(!process.env.PROMPTFOO_TRACE_MATRIXONE_URL){
      const db=new DatabaseSync(path.join(process.env.PROMPTFOO_CONFIG_DIR!,'promptfoo.db'));
      db.exec('CREATE TABLE evals (id TEXT PRIMARY KEY); INSERT INTO evals VALUES (\'eval-local\'); CREATE TABLE traces (id TEXT PRIMARY KEY,trace_id TEXT NOT NULL UNIQUE,evaluation_id TEXT REFERENCES evals(id),test_case_id TEXT,created_at INTEGER,metadata TEXT); CREATE TABLE spans(id TEXT PRIMARY KEY,trace_id TEXT REFERENCES traces(trace_id),span_id TEXT,parent_span_id TEXT,name TEXT,start_time INTEGER,end_time INTEGER,attributes TEXT,status_code INTEGER,status_message TEXT, UNIQUE(trace_id,span_id));');db.close();
    }
    assert.equal((await store.addSpans('missing',[],{warnIfMissingTrace:false})).stored,false);
    await store.createTrace({traceId:id,evaluationId:'eval-local',testCaseId:'summarize',metadata:{lang:'中文'}});
    await store.createTrace({traceId:id,evaluationId:'eval-local',testCaseId:'ignored'});
    const spans=[{spanId:root,name:'model',startTime:1000,endTime:1040,attributes:{'gen_ai.usage.input_tokens':3,'gen_ai.system':'local'}},{spanId:child,parentSpanId:root,name:'summary',startTime:1010,endTime:1030,attributes:{sample:'本地摘要'}}];
    assert.equal((await store.addSpans(id,spans)).stored,true);
    assert.equal((await store.addSpans(id,spans)).stored,true);
    await store.deleteOldTraces(7);
  }else{
    const trace=await store.getTrace(id);
    assert.equal(trace?.testCaseId,'summarize');
    const spans=await store.getSpans(id,{includeInternalSpans:true});
    assert.equal(spans.length,2);assert.equal(spans[1].parentSpanId,root);
    assert.equal(spans[0].attributes?.['gen_ai.usage.input_tokens'],3);
    assert.deepEqual(await store.getTraceMetadata(id),{lang:'中文'});
    assert.equal((await store.getTracesByEvaluation('eval-local')).length,1);
    writeFileSync(receipt,JSON.stringify([trace?.testCaseId,spans,trace?.metadata]));
  }
}
run().then(()=>process.exit(0)).catch(error=>{console.error(error);process.exit(1);});
