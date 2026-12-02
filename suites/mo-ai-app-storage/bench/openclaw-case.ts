import assert from "node:assert/strict";
import {writeFileSync} from "node:fs";
import {DatabaseSync} from "node:sqlite";
import {openReportRunJournal} from "./src/run-journal";
import {TEAM_REPORTS_SCHEMA_SQL} from "./src/store-schema";
const [phase,filename,receipt]=process.argv.slice(2);
const sqlite=new DatabaseSync(filename);
if(!process.env.OPENCLAW_TEAM_REPORT_RUNS_MATRIXONE_URL) sqlite.exec(TEAM_REPORTS_SCHEMA_SQL);
const journal=openReportRunJournal(sqlite,process.env.OPENCLAW_TEAM_REPORT_RUNS_MATRIXONE_URL);
try {
  const periods=[{period:"day" as const,key:"2026-12-01"}];
  if(phase==="warm"){
    for(const [id,time] of [["a",1],["b",5],["c",3],["d",3]] as const)
      journal.start({id,startedAtMs:time,kind:"manual",periods});
    journal.finish("a",{finishedAtMs:2,status:"error",error:"old"});
    journal.finish("c",{finishedAtMs:4,status:"ok",stats:{documents:3,label:"本地 🪶"}});
    journal.finish("d",{finishedAtMs:4,status:"error",error:"模型超时"});
    assert.throws(()=>journal.finish("c",{status:"ok",finishedAtMs:5}),/not running/);
    assert.equal(journal.prune(3),1);
  }else{
    const rows=journal.list(10,{kind:"manual"});
    assert.deepEqual(rows.map(r=>[r.id,r.status]),[["b","running"],["c","ok"],["d","error"]]);
    assert.deepEqual(journal.list(1,{status:"ok"})[0].stats,{documents:3,label:"本地 🪶"});
    assert.equal(rows[2].error,"模型超时");
    assert.deepEqual(rows[1].periods,periods);
    writeFileSync(receipt,JSON.stringify(rows));
  }
} finally {journal.close();sqlite.close();}
