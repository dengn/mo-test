import { strict as assert } from 'node:assert';
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { listWorkflowNodeSessions, upsertWorkflowNodeSession } from '@archon/core/db/workflow-node-sessions';

async function main() {
  const [mode, variant, fixtures, output] = process.argv.slice(2);
  const legacy = variant === 'legacy' || variant === 'inherited';
  const sizes = [65535, 65536, 1048576];
  const scope = {workflow_name: '摘要 workflow', scope_key: 'reopened'};
  const matches: Record<string, string> = {};
  if (mode === 'write') {
    for (const size of sizes) {
      const value = readFileSync(join(fixtures, String(size)), 'utf8');
      assert.equal(Buffer.byteLength(value), size);
      const record = {...scope, node_id: String(size), provider: 'local', model: 'test',
        provider_session_id: value, last_run_id: null};
      if (legacy && size > 65535) {
        await assert.rejects(upsertWorkflowNodeSession(record), /larger than Dest length 65535/);
      } else {
        await upsertWorkflowNodeSession(record);
      }
    }
  } else {
    const rows = await listWorkflowNodeSessions(scope);
    const expected = legacy ? [65535] : sizes;
    assert.deepEqual(rows.map(r=>Number(r.node_id)).sort((a,b)=>a-b), expected);
    for (const r of rows) {
      assert.equal(r.provider_session_id, readFileSync(join(fixtures,r.node_id),'utf8'));
      assert.equal(r.provider, 'local');
      assert.equal(r.model, 'test');
      assert.equal(r.last_run_id, null);
      assert.ok(Number.isFinite(Date.parse(r.updated_at)));
      matches[r.node_id] = createHash('sha256').update(r.provider_session_id).digest('hex');
    }
  }
  writeFileSync(output, JSON.stringify(matches));
}
main().then(()=>process.exit(0)).catch(error=>{console.error(error);process.exit(1);});
