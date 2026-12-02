import assert from 'node:assert/strict';
import { readFileSync,writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { DatabaseSync } from 'node:sqlite';
import path from 'node:path';
const [phase,receipt]=process.argv.slice(2);
const source=process.env.PROMPTFOO_CASE_SOURCE??path.resolve(__dirname,'../sources/promptfoo');
const {getTraceStore}=createRequire(path.join(source,'package.json'))('./src/tracing/store.ts');
const store=getTraceStore(), id='1'.repeat(32), root='1'.repeat(16), child='2'.repeat(16);
async function run(){
  if(phase==='warm'){
    if(!process.env.PROMPTFOO_TRACE_MATRIXONE_URL){
      const db=new DatabaseSync(path.join(process.env.PROMPTFOO_CONFIG_DIR!,'promptfoo.db'));
      db.exec("CREATE TABLE evals(id TEXT PRIMARY KEY); INSERT INTO evals VALUES('eval-local')");
      for(const name of ['0015_zippy_wallop.sql','0025_broken_emma_frost.sql']){
        db.exec(readFileSync(path.join(source,'drizzle',name),'utf8'));
      }
      db.close();
    }
    assert.equal((await store.addSpans('missing',[],{warnIfMissingTrace:false})).stored,false);
    await store.createTrace({traceId:id,evaluationId:'eval-local',testCaseId:'summarize',metadata:{lang:'中文'}});
    await store.createTrace({traceId:id,evaluationId:'eval-local',testCaseId:'ignored'});
    const spans=[{spanId:root,name:'model',startTime:1000,endTime:1040,attributes:{'gen_ai.usage.input_tokens':3,'gen_ai.system':'local'}},{spanId:child,parentSpanId:root,name:'summary',startTime:1010,endTime:1030,attributes:{sample:'本地摘要'}}];
    assert.equal((await store.addSpans(id,spans)).stored,true);
    assert.equal((await store.addSpans(id,spans)).stored,true);
    await assert.rejects(store.createTrace({traceId:'3'.repeat(32),evaluationId:'missing-evaluation',testCaseId:'summary'}));
    const clock=Date.now;
    try {
      Date.now=()=>clock()-30*86400000;
      await store.createTrace({traceId:'4'.repeat(32),evaluationId:'eval-local',testCaseId:'expired'});
    } finally{Date.now=clock;}
    assert.equal((await store.addSpans('4'.repeat(32),[spans[0]])).stored,true);
    await store.deleteOldTraces(7);
  }else{
    assert.equal(await store.getTrace('3'.repeat(32)),null);
    assert.equal(await store.getTrace('4'.repeat(32)),null);
    assert.deepEqual(await store.getSpans('4'.repeat(32)),[]);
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
