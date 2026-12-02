import assert from 'node:assert/strict';
import path from 'node:path';
import {writeFileSync} from 'node:fs';
import {openVecStore} from './vec_store';
const [phase,dir,receipt]=process.argv.slice(2);
const v=(axis:number)=>{const x=new Float32Array(512);x[axis]=1;return x;};
async function run(){
  const a=openVecStore(path.join(dir,'a')),b=openVecStore(path.join(dir,'b'));
  const file=(id:string,axis:number,title:string)=>({id,kind:'text' as any,bytes:30,mtime:10,sha1:'v'+axis,chunks:[{title,content:'资料 '+title,embedding:v(axis)}]});
  try{
    if(phase==='warm'){
      await a.setFileStatus('docs/a','processing',{kind:'text' as any,bytes:1,mtime:1,sha1:'old'});
      const prior=await a.upsertFile(file('docs/a',2,'draft'));
      assert.equal((await a.upsertFile(file('docs/a',0,'甲'))).fileId,prior.fileId);
      await a.upsertFile(file('docs/b',1,'乙'));
      await a.upsertFile(file('drop',2,'删'));assert.equal(await a.deleteFile('drop'),true);assert.equal(await a.deleteFile('drop'),false);
      await b.upsertFile(file('docs/a',1,'隔离'));
    } else {
      assert.equal(a.getFile('drop'),null);assert.deepEqual(a.statusSummary(),{ready:2,pending:0,failed:0,processing:0,total:2});
      assert.equal(a.findBySha1('v0')?.rel_path,'docs/a');
      const hits=a.search(v(0),{k:2,dir:'docs'});
      assert.equal(hits[0].rel_path,'docs/a');assert.equal(hits[0].distance,0);assert.ok(Math.abs(hits[1].distance-Math.SQRT2)<0.0001);
      const result=[hits.map(x=>[x.rel_path,x.title]),a.readFileChunks('docs/a'),b.search(v(1),{k:1})[0].title];
      assert.deepEqual(result,[[['docs/a','甲'],['docs/b','乙']],[{chunk_idx:1,title:'甲',content:'资料 甲'}],'隔离']);
      writeFileSync(receipt,JSON.stringify(result));
    }
  } finally {a.close();b.close();}
}
run().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1)});
