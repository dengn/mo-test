import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import path from 'node:path';
import {PGlite} from '@electric-sql/pglite';
const app=process.env.CLAUDE_CASE_SOURCE!;
const {requireRateLimit}=await import(path.join(app,'src/server/middleware/rate-limit.ts'));
const pg=process.env.CLAUDE_MEM_MATRIXONE_RATE_LIMIT_URL?null:new PGlite(process.env.CLAUDE_CASE_PG);
if(pg && process.argv[2]==='warm') {
  const text=readFileSync(path.join(app,'src/storage/postgres/schema.ts'),'utf8');
  const ddl=text.match(/CREATE TABLE IF NOT EXISTS rate_limit_counters \([\s\S]*?\);/);
  assert.ok(ddl);
  await pg.exec(ddl[0]);
}
const middleware=requireRateLimit(pg,{windowSec:86400,max:2});
Date.now=()=>Date.UTC(2026,10,10,10);
async function request(key:string) {
  let code=0;
  const res:any={setHeader:()=>res,set:()=>res,status:(v:number)=>{code=v;return res},json:()=>res};
  await middleware({authContext:{apiKeyId:key}},res,()=>{code=200});
  return code;
}
if(process.argv[2]==='warm') {
  assert.deepEqual([await request('a'),await request('a'),await request('a'),await request('b')],[200,200,429,200]);
} else {
  const codes=[await request('a'),await request('b'),await request('b')];
  assert.deepEqual(codes,[429,200,429]);
  writeFileSync(process.env.CLAUDE_CASE_RECEIPT!,JSON.stringify(codes));
}
if(pg)await pg.close();
process.exit(0);
