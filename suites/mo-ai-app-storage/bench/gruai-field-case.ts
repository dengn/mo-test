import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync,writeFileSync} from "node:fs";
import {openEventStore,closeEventStore,readRecentEvents} from "./server/db";
import {processStoredEvent} from "./server/hooks/event-receiver";

async function main() {
  const [phase,receipt,id,field="metadata"] = process.argv.slice(2);
  await openEventStore();
  try {
    if (phase==="open") return;
    if (phase === "write") {
      const answer=readFileSync(0,"utf8");
      const event=await processStoredEvent({type:"task_completed",sessionId:id,
        timestamp:"2026-12-01T00:00:00Z",...(field==="metadata"?{metadata:{answer}}:{[field]:answer})});
      assert.equal(event.message,field==="message"?answer:"Task completed");
    } else {
      const rows=(await readRecentEvents(10)).filter(r=>r.sessionId===id);
      assert.equal(rows.length,1);
      const answer=field==="metadata"?rows[0].metadata?.answer:field==="message"?rows[0].message:rows[0].project;
      assert.equal(typeof answer,"string");
      writeFileSync(receipt,JSON.stringify({bytes:Buffer.byteLength(answer as string),
        sha256:createHash("sha256").update(answer as string).digest("hex")}));
    }
  } finally {
    await closeEventStore();
  }
}
main().catch(error=>{console.error(error);process.exit(1)});
