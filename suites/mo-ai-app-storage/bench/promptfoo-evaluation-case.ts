import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { DatabaseSync } from 'node:sqlite';

const [phase,receipt] = process.argv.slice(2);
const source = process.env.PROMPTFOO_CASE_SOURCE ?? path.resolve(__dirname, '../sources/promptfoo');
const requireSource = createRequire(path.join(source,'package.json'));
const {getDb}=requireSource('./src/database/index.ts');
const {deleteTraceRecordsForEvals}=requireSource('./src/database/evalDeletion.ts');
const {getTraceStore}=requireSource('./src/tracing/store.ts');
const store=getTraceStore();
const localPath = path.join(process.env.PROMPTFOO_CONFIG_DIR!, 'promptfoo.db');
const traceId = (i:number) => i.toString(16).padStart(32,'0');
const spanId = (i:number) => i.toString(16).padStart(16,'0');
const text = (size:number) => 'x'.repeat(size);
const digest = (value:string) => createHash('sha256').update(value).digest('hex');

async function run(){
  if(phase==='write'){
    const db=new DatabaseSync(localPath);
    db.exec("CREATE TABLE evals(id TEXT PRIMARY KEY); INSERT INTO evals VALUES ('keep'),('delete')");
    for(const name of ['0015_zippy_wallop.sql','0025_broken_emma_frost.sql']){
      db.exec(readFileSync(path.join(source,'drizzle',name),'utf8'));
    }
    db.close();
    for(const [id,parent] of [[1,'keep'],[2,'delete']] as const){
      await store.createTrace({traceId:traceId(id),evaluationId:parent,testCaseId:'summary'});
      assert.equal((await store.addSpans(traceId(id),[{spanId:spanId(1),name:'generation',startTime:100,attributes:{
        sample:text(1024), authorization:'synthetic-placeholder', 'gen_ai.usage.input_tokens':15
      }}])).stored,true);
    }
    let orphan='accepted';
    try{await store.createTrace({traceId:traceId(3),evaluationId:'missing',testCaseId:'summary'});}
    catch(e){orphan=String(e).slice(0,280);}
    const fields=[];
    for(const field of ['name','statusMessage'] as const){
      for(const size of [65535,65536,1048576]){
        const index=4+fields.length;
        const candidate={spanId:spanId(index),name:'summary',startTime:100+index,[field]:text(size)};
        try{
          assert.equal((await store.addSpans(traceId(1),[candidate])).stored,true);
          fields.push({field,size,id:candidate.spanId,accepted:true});
        }catch(e){fields.push({field,size,id:candidate.spanId,accepted:false,error:String(e).slice(0,240)});}
      }
    }
    writeFileSync(receipt,JSON.stringify({orphan,fields}));
  }else if(phase==='large'){
    for(const [i,field] of ['name','statusMessage'].entries()){
      const item={spanId:spanId(20+i),name:'summary',startTime:200+i,[field]:text(1048576)};
      assert.equal((await store.addSpans(traceId(1),[item])).stored,true);
    }
    writeFileSync(receipt,JSON.stringify({bytes:1048576}));
  }else if(phase==='rollback'||phase==='delete'||phase==='recreate'){
    try { await (await getDb()).transaction(async (tx:any)=>{
      await deleteTraceRecordsForEvals(tx,['delete']);
      const {sql}=createRequire(path.join(source,'package.json'))('drizzle-orm');
      await tx.run(sql`DELETE FROM evals WHERE id='delete'`);
      if (phase==='recreate') await tx.run(sql`INSERT INTO evals(id) VALUES('delete')`);
      if (phase==='rollback') throw new Error('ROLL_BACK_TEST_DELETION');
    }); } catch(error) {
      if (phase!=='rollback'||String(error)!=='Error: ROLL_BACK_TEST_DELETION') throw error;
    }
    writeFileSync(receipt,JSON.stringify({action:phase}));
  }else{
    const visible=await store.getSpans(traceId(1));
    const raw=await store.getSpans(traceId(1),{sanitizeAttributes:false});
    const ui=visible.find(r=>r.spanId===spanId(1))!.attributes!;
    const oracle=raw.find(r=>r.spanId===spanId(1))!.attributes!;
    assert.equal(ui.sample,'x'.repeat(400)+'…');assert.equal(oracle.sample,text(1024));
    assert.equal(ui.authorization,'<redacted>');assert.equal(oracle.authorization,'synthetic-placeholder');
    assert.equal(ui['gen_ai.usage.input_tokens'],15);
    const signatures=raw.filter(r=>r.spanId!==spanId(1)).map(r=>({
      id:r.spanId,nameBytes:Buffer.byteLength(r.name),nameSha256:digest(r.name),
      statusBytes:r.statusMessage?Buffer.byteLength(r.statusMessage):0,statusSha256:r.statusMessage?digest(r.statusMessage):null
    }));
    writeFileSync(receipt,JSON.stringify({keep:!!(await store.getTrace(traceId(1))),deleted:!!(await store.getTrace(traceId(2))),
      orphan:!!(await store.getTrace(traceId(3))),deletedEvaluationResults:(await store.getTracesByEvaluation('delete')).length,
      defaultSampleCodeUnits:ui.sample.length,rawSampleBytes:Buffer.byteLength(oracle.sample),rawSampleSha256:digest(oracle.sample),signatures}));
  }
}
run().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1);});
