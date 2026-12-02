import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import {openKnowledgeDatabase} from './src/services/rag/database.node';
async function run(){
  const store=openKnowledgeDatabase(new URL(process.env.OGAM_TEST_URL!));
  await store.ensureReady();
  if(process.argv[2]==='warm'){
    let i=0;
    for(const [projectId,name,documentId] of [['a','alpha','f1'],['a','beta','f2'],['b','alpha','f1']]){
      const id=store.insertDocument({projectId,name,documentId,path:'/local/'+name,size:20,syncId:'sync-'+(++i),createdAt:'2026-01-01T00:00:0'+i+'Z'});
      if(i===1)store.setDocumentId(id,'f3');
      if(i===2)store.toggleEnabled(id,false);
    }
    const d=store.insertDocument({projectId:'a',name:'discard',documentId:'tmp',path:'/local/tmp',size:0,syncId:'discard'});
    store.deleteDocument(d);
  }else{
    const out={items:store.getDocumentsByProject('a').map(r=>[r.name,r.document_id,r.enabled]),enabled:store.getEnabledDocumentsByProject('a').map(r=>r.sync_id),b:store.getDocumentsByProject('b').map(r=>r.document_id),all:store.getAllDocumentIds().sort(),byPath:store.countByPath('/local/alpha')};
    assert.deepEqual(out,{items:[['beta','f2',0],['alpha','f3',1]],enabled:['sync-1'],b:['f1'],all:['f1','f2','f3'],byPath:2});
    assert.equal(store.getDocumentBySyncId('discard'),undefined);
    writeFileSync(process.env.OGAM_RECEIPT!,JSON.stringify(out));
  }
}
run().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1);});
