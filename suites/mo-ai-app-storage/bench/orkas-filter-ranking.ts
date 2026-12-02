import assert from 'node:assert/strict';
import { writeFileSync } from 'node:fs';
import { openVecStore, type VecKind, type VecSearchOpts } from './vec_store';

const [phase, directory, receipt] = process.argv.slice(2);
const literalDir = 'reports_%!';
const files = [
  {id: 'nearby/notes', kind: 'text', first: 1, n: 506},
  {id: 'reportsAB!/overview', kind: 'text', first: 507, n: 1},
  {id: literalDir + '/two', kind: 'pdf', first: 510, n: 2},
  {id: literalDir + '/three', kind: 'pdf', first: 512, n: 3},
  {id: literalDir + '/in-progress', kind: 'pdf', first: 0, n: 1}
];
function embedding(i: number) {
  const v = new Float32Array(512);
  v[0] = 1;
  v[1] = i / 1024;
  return v;
}
const cases: Record<string, VecSearchOpts> = {
  unfiltered: {k: 5}, directory: {dir: literalDir + '/', k: 5},
  file: {path: '/' + literalDir + '/two', k: 5}, kind: {kind: 'pdf' as VecKind, k: 5},
  joint: {path: literalDir + '/three', dir: literalDir, kind: 'pdf' as VecKind, k: 5},
  missing: {dir: 'no-such-directory', k: 5}
};
async function run() {
  const store = openVecStore(directory);
  try {
    if (phase === 'write') {
      for (const f of files) {
        const chunks = Array.from({length: f.n}, (_, j) => ({
          title: 'chunk-' + (f.first+j), content: 'source ' + f.id + ' ' + j, embedding: embedding(f.first+j)
        }));
        await store.upsertFile({id: f.id, kind: f.kind as VecKind, bytes: chunks.reduce((s,c) => s+Buffer.byteLength(c.content),0),
          mtime: 1, sha1: String(f.first), chunks});
      }
      await store.setFileStatus(files[4].id, 'processing');
    } else {
      const restored = store.listFiles();
      assert.equal(restored.length, files.length);
      for (const f of files) {
        const row = store.getFile(f.id);
        assert.equal(row?.status, f === files[4] ? 'processing' : 'ready');
        const chunks = store.readFileChunks(f.id);
        assert.equal(chunks.length, f.n);
        chunks.forEach((c, j) => {
          assert.equal(c.content, 'source ' + f.id + ' ' + j);
          assert.equal(c.chunk_idx, j+1);
        });
      }
      const rankings: Record<string, unknown> = {};
      for (const [name, opts] of Object.entries(cases)) {
        const matches=store.search(embedding(0), opts);
        rankings[name]=matches.map(row => ({
          id: row.rel_path, index: row.chunk_idx, title: row.title, score: row.score, distance: row.distance
        }));
      }
      writeFileSync(receipt, JSON.stringify({pid: process.pid, chunks: files.reduce((s,f)=>s+f.n,0),rankings}));
    }
  } finally { store.close(); }
}
run().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1)});
