import assert from 'node:assert/strict';
import { writeFileSync } from 'node:fs';
import path from 'node:path';
import { createVectorStore } from './src/index';
function embedding(axis: number) {
  const v = Array(1536).fill(0);
  v[axis]=1;
  return v;
}
async function main() {
  const folder=process.env.OAB_CASE_DIR!;
  const open = (partitionKey: string) => createVectorStore({
    storeName: 'knowledge', partitionKey, baseDir:path.join(folder,partitionKey),
    generateEmbeddings: async () => embedding(0),
  });
  const store=await open('primary');
  const other=await open('secondary');
  const put=(id:string, axis:number, content:string)=>({id,embedding:embedding(axis),content,metadata:{kind:'note',language:'中文'},sessionId:'session'});
  if (process.argv[2]==='warm') {
    await store.set('east',put('east',1,'第一版'));
    await store.upsert(put('north',0,'北'));
    await store.upsert(put('east',1,'第二版'));
    await store.set('obsolete',put('obsolete',2,'旧'));
    await store.delete('obsolete');
    await other.set('east',put('east',2,'单独分区'));
  } else {
    const east=await store.get('east');
    assert.equal(east?.content,'第二版');
    assert.equal(east?.sessionId,'session');
    assert.deepEqual(east?.metadata,{kind:'note',language:'中文'});
    assert.equal(await store.get('obsolete'),null);
    const nearest=await store.search('朝北',1);
    assert.deepEqual(nearest.map(e=>e.id),['north']);
    assert.equal((await other.get('east'))?.content,'单独分区');
    const page=await store.entries({limit:1,offset:0});
    assert.equal(page.items.length,1);
    assert.equal(page.hasMore,true);
    assert.equal(page.total,2);
    assert.equal((await store.getMetadata()).itemCount,2);
    writeFileSync(process.env.OAB_RECEIPT!,JSON.stringify({nearest:nearest.map(e=>e.id),east:east?.content,count:page.total,other:(await other.get('east'))?.content}));
  }
}
main().then(()=>process.exit(0)).catch(err=>{console.error(err);process.exit(1);});
