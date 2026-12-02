import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { writeFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { openReportRunJournal } from "./src/run-journal";
import { TEAM_REPORTS_SCHEMA_SQL } from "./src/store-schema";

const [backend, phase, sqlitePath, out] = process.argv.slice(2);
const sql = new DatabaseSync(sqlitePath);
if (backend === "sqlite") sql.exec(TEAM_REPORTS_SCHEMA_SQL);
const store = openReportRunJournal(sql, backend === "matrixone" ? process.env.PACKET_MATRIXONE_URL : undefined);
const size = 64 << 20;
const digest = (s: string) => createHash("sha256").update(s).digest("hex");
function large() {
  const prefix = "离线样本 🪶 ";
  const n = size - Buffer.byteLength(prefix);
  return prefix + createHash("shake256", {outputLength: Math.ceil(n/4)*3})
    .update("MatrixOne application fixture " + size).digest("base64").slice(0, n);
}
const id = "packet-retry";
const finish = (label: string) => store.finish(id, {finishedAtMs: 101, status: "ok", stats: {label}});
try {
  if (phase === "write") {
    store.start({id, kind: "manual", startedAtMs: 100, periods: [{period: "day",key: "2026-12-01"}]});
    if (backend === "matrixone") assert.throws(() => finish(large()), /max_allowed_packet/);
    else finish(large());
  } else if (phase === "recover") {
    const rows = store.list(2, {kind: "manual"});
    assert.equal(rows.length, 1);
    const before = rows[0].status;
    if (backend === "matrixone") {
      assert.equal(before, "running");
      assert.ok(rows[0].stats == null);
      finish("recovered");
    } else {
      assert.equal(before, "ok");
      assert.equal(digest(String(rows[0].stats?.label)),digest(large()));
    }
    assert.throws(() => finish("second finish"), /is not running/);
    writeFileSync(out,JSON.stringify({before, duplicateFinishRejected: true}));
  } else {
    const rows = store.list(2, {kind: "manual"});
    assert.deepEqual(rows.map(r => [r.id,r.status,r.finishedAtMs]),[[id,"ok",101]]);
    const label = String(rows[0].stats?.label);
    assert.equal(label,backend === "matrixone" ? "recovered" : large());
    writeFileSync(out,JSON.stringify({records: rows.length, status: rows[0].status,
      retainedBytes: Buffer.byteLength(label), retainedSha256: digest(label)}));
  }
} finally {
  store.close();
  sql.close();
}
