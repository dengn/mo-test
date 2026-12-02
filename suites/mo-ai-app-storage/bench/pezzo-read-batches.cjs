require('reflect-metadata');
const assert = require('node:assert/strict');
const {join} = require('node:path');
const {performance} = require('node:perf_hooks');
const {PrismaService} = require(join(process.env.PEZZO_KIT,'prisma.service.ts'));
const {PromptEnvironmentsService} = require(join(process.env.PEZZO_KIT,'prompt-environments/prompt-environments.service.ts'));

async function main() {
  const [mode, rawWidth, rawKeys, rawSeconds] = process.argv.slice(2);
  const width = Number(rawWidth), keys = Number(rawKeys), seconds = Number(rawSeconds);
  const db = new PrismaService({log:[{level:'query',emit:'event'}]});
  const repo = new PromptEnvironmentsService(db);
  let queries = 0, batches = 0;
  db.$on('query', event => {
    if (/^\s*SELECT\b/i.test(event.query) && /PromptEnvironment/i.test(event.query)) {
      queries++;
      if (/\bIN\s*\(/i.test(event.query)) batches++;
    }
  });
  async function get(index) {
    const key = 'record-'+index;
    const row = await repo.getPromptEnvironment(key,key);
    assert.equal(row?.id,key+'_'+key);
    assert.equal(row?.promptVersionSha,key);
    assert.equal(row?.publishedById,'author');
  }
  try {
    await db.$connect();
    if (mode === 'verify') {
      for (let start=0; start<keys; start+=16)
        await Promise.all(Array.from({length:Math.min(16,keys-start)},(_,j)=>get(start+j)));
      return {checked:keys, distinct:keys,select_statements:queries};
    }
    await get(0);
    queries=0; batches=0;
    const latency=[], failures=[];
    let calls=0,good=0,errors=0,peakRss=process.memoryUsage().rss;
    const start=performance.now();
    do {
      await Promise.all(Array.from({length:width},async ()=>{
        const seq=calls++;
        const key=mode==='hot'?0:((seq*151+17)%keys);
        const before=performance.now();
        try { await get(key);good++;latency.push(performance.now()-before); }
        catch(error) {errors++;if(failures.length<3)failures.push(String(error));}
      }));
      peakRss=Math.max(peakRss,process.memoryUsage().rss);
    } while (!errors && performance.now()-start<seconds*1000);
    const elapsed=(performance.now()-start)/1000;
    latency.sort((a,b)=>a-b);
    return {mode,width,keys:mode==='hot'?1:keys,calls,ack:good,errors,first_errors:failures,
            elapsed_seconds:elapsed,ops_s:good/elapsed,p95_ms:latency[Math.max(0,Math.ceil(latency.length*.95)-1)],
            select_statements:queries,sql_in_statements:batches,app_reads_per_select:queries?good/queries:null,
            peak_node_rss_bytes:peakRss};
  } finally { await db.$disconnect(); }
}
main().then(data=>console.log('RESULT '+JSON.stringify(data))).catch(e=>{console.error(e);process.exitCode=1;});
