import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { writeFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { openReportRunJournal as previous } from "./src/run-journal-before";
import { openReportRunJournal as current } from "./src/run-journal";
import { TEAM_REPORTS_SCHEMA_SQL } from "./src/store-schema";

const [target,out] = process.argv.slice(2);
const sqlite = new DatabaseSync(":memory:");
sqlite.exec(TEAM_REPORTS_SCHEMA_SQL);
const periods = [{period:"day" as const,key:"2026-12-01"}];
function body(bytes:number) {
  const prefix="离线样本 🪶 ";
  const n=bytes-Buffer.byteLength(prefix);
  return prefix+createHash("shake256",{outputLength:Math.ceil(n/4)*3})
    .update("MatrixOne application fixture "+bytes).digest("base64").slice(0,n);
}
const setup=(store:any,id:string,size:number)=>{
  store.start({id,kind:"manual",startedAtMs:100,periods});
  store.finish(id,{finishedAtMs:101,status:"ok",stats:{label:body(size)}});
};
const old=previous(sqlite,target);
try {
  setup(old,"existing",65523);
  assert.throws(()=>setup(old,"formerly-too-wide",65524),/too long|larger than/i);
} finally {old.close();}
const reference=current(sqlite);
setup(reference,"existing",65523);
setup(reference,"formerly-too-wide",65524);
let database=current(sqlite,target);
try {
  assert.equal(database.list(5,{status:"ok"})[0].stats?.label,body(65523));
  database.finish("formerly-too-wide",{finishedAtMs:101,status:"ok",stats:{label:body(65524)}});
  setup(database,"larger",65536);
  setup(reference,"larger",65536);
} finally {database.close();}
database=current(sqlite,target);
try {
  const expected=reference.list(5,{status:"ok"});
  const actual=database.list(5,{status:"ok"});
  assert.deepEqual(actual,expected);
  writeFileSync(out,JSON.stringify(actual.map(row=>({id:row.id,
    bytes:Buffer.byteLength(String(row.stats?.label)),
    sha256:createHash("sha256").update(String(row.stats?.label)).digest("hex")}))));
} finally {database.close();reference.close();sqlite.close();}
