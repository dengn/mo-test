import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync,writeFileSync} from "node:fs";
import {openVecStore} from "./vec_store";

const [phase,dir,name,receipt]=process.argv.slice(2);
const vector=(axis:number)=>{const v=new Float32Array(512);v[axis]=1;return v;};
const regularChunk=(i:number)=>("part "+i+" ").padEnd(400,"x");
async function main(){
  const store=openVecStore(dir);
  try {
    if(phase==="open")return;
    const id=name+"/document";
    if(phase==="write"){
      const values=name==="batch"?Array.from({length:512},(_,i)=>regularChunk(i)):[readFileSync(0,"utf8")];
      await store.upsertFile({id,kind:"text" as any,bytes:values.reduce((n,v)=>n+Buffer.byteLength(v),0),
        mtime:1,sha1:name,chunks:values.map((content,i)=>({title:"part-"+i,content,embedding:vector(i)}))});
    } else {
      const rows=store.readFileChunks(id);
      const indices=name==="batch"?[0,127,255,511]:[0];
      assert.equal(rows.length,name==="batch"?512:1);
      for(let i=0;i<rows.length;i++){
        assert.equal(rows[i].chunk_idx,i+1);
        assert.equal(rows[i].title,"part-"+i);
        if(name==="batch")assert.equal(rows[i].content,regularChunk(i));
      }
      for(const i of indices){
        const hits=store.search(vector(i),{k:1,dir:name});
        assert.equal(hits[0].rel_path,id);assert.equal(hits[0].distance,0);assert.equal(hits[0].title,"part-"+i);
      }
      const content=rows.map(r=>r.content).join("");
      writeFileSync(receipt,JSON.stringify({chunks:rows.length,bytes:Buffer.byteLength(content),
        sha256:createHash("sha256").update(content).digest("hex"),nearestIndicesChecked:indices}));
    }
  } finally {store.close();}
}
main().then(()=>process.exit(0)).catch(error=>{console.error(error);process.exit(1)});
