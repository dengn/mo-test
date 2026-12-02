import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { createVectorStore } from './src/index';

async function main() {
  const [phase, variant, fixtures, evidence] = process.argv.slice(2);
  const sizes = [65535, 65536, 1048576];
  const unit = (axis: number) => Array.from({length:1536}, (_, i) => Number(i === axis));
  const store = await createVectorStore({
    storeName:'knowledge', partitionKey:'large-documents',
    baseDir:join(fixtures, 'sqlite-vector-data'), generateEmbeddings:async (word:string) => unit(Number(word))
  });
  const result:Record<string,unknown> = {};
  for (const [index,size] of sizes.entries()) {
    const id = 'document-'+size;
    const content = readFileSync(join(fixtures,String(size)), 'utf8');
    const expected = Buffer.from(content);
    const metadata = {size,unicode:'资料'};
    const embedding = unit(index);
    if (phase === 'write') {
      try {
        await store.upsert({id, content, metadata, embedding, sessionId:'documents'});
      } catch (error) {
        if (variant !== 'legacy' || size <= 65535) throw error;
        assert.match(String(error), /src length.*larger than dest length 65535/i);
        result[id] = {accepted:false, error:String(error)};
        continue;
      }
      assert(variant !== 'legacy' || size <= 65535);
      result[id] = {accepted:true};
    } else {
      const row = await store.get(id);
      if (['legacy','inherited'].includes(variant) && size > 65535) {
        assert.equal(row,null);
        result[id] = null;
        continue;
      }
      assert.equal(row?.id,id);
      assert.deepEqual(Buffer.from(row!.content),expected);
      assert.deepEqual(row!.metadata, metadata);
      assert.equal(row!.sessionId, 'documents');
      assert.deepEqual(row!.embedding,embedding);
      const top = await store.search(String(index),1);
      assert.equal(top[0].id,id);
      result[id]={bytes:expected.length,sha256:createHash('sha256').update(row!.content).digest('hex'),
                 dimensions:embedding.length, nearest:top[0].id};
    }
  }
  writeFileSync(evidence,JSON.stringify(result));
}
main().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1);});
