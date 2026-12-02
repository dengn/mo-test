import { writeFileSync } from 'node:fs';
import { openEventStore, persistEvent, readRecentEvents, closeEventStore } from './server/db';
import { processStoredEvent } from './server/hooks/event-receiver';
import assert from 'node:assert/strict';

async function main() {
  await openEventStore();
  try {
    if (process.argv[2] === 'warm') {
      const first = await processStoredEvent({type:'task_completed',sessionId:'local-one',timestamp:'2026-11-01T01:00:00.000Z',metadata:{task:42}});
      assert.equal(first.message,'Task completed');
      await persistEvent({...first,message:'复核完成'});
      await processStoredEvent({type:'stop',sessionId:'local-two',timestamp:'2026-11-02T01:00:00.000Z'});
    } else {
      const records=await readRecentEvents();
      assert.deepEqual(records.map(row=>row.sessionId),['local-two','local-one']);
      assert.equal(records[0].message,'Agent session stopped');
      assert.equal(records[1].message,'复核完成');
      assert.deepEqual(records[1].metadata,{task:42});
      assert.deepEqual((await readRecentEvents(1)).map(row=>row.id),[records[0].id]);
      writeFileSync(process.env.GRUAI_RECEIPT!,JSON.stringify(records.map(({id,...row})=>row)));
    }
  } finally {
    await closeEventStore();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
