import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
const project=process.env.VANE_CASE_PROJECT!;
async function source(name:string){return import(pathToFileURL(path.join(project,name)).href);}
async function main(){
  const {chatStore}=await source('src/lib/db/chat-store.ts');
  const listRoute=await source('src/app/api/chats/route.ts');
  const byId=await source('src/app/api/chats/[id]/route.ts');
  const request=new Request('http://localhost/api/chats');
  const ctx=(id:string)=>({params:Promise.resolve({id})});
  if(process.argv[2]==='warm'){
    for(const id of ['a','b']){
      await chatStore.create({id,title:'对话 '+id,createdAt:'2026-01-01T00:00:0'+(id==='a'?1:2)+'Z',sources:[],files:[{name:'附件',fileId:'file-'+id}]});
      for(const n of [1,2])await chatStore.addMessage({chatId:id,backendId:'local',messageId:id+n,query:'问题 '+n,createdAt:'2026-01-01',responseBlocks:[],status:'answering'});
      await chatStore.complete(id,id+'1',[{type:'text',data:'回答 '+id}]);
    }
    const msg=await chatStore.findMessage('b','b1');
    await chatStore.resetMessage('b','b1',msg.id,'retry');
    return;
  }
  const list=await listRoute.GET(request);
  assert.equal(list.status,200);
  const chats=(await list.json()).chats;
  assert.equal(chats.length,2);
  const details=[];
  for(const id of ['a','b']){
    const response=await byId.GET(request,ctx(id));
    assert.equal(response.status,200);
    const data=await response.json();
    assert.equal(data.chat.files[0].fileId,'file-'+id);
    assert.equal(data.messages.length,id==='a'?2:1);
    const first=data.messages[0];
    assert.equal(first.status,id==='a'?'completed':'answering');
    assert.deepEqual(first.responseBlocks,id==='a'?[{type:'text',data:'回答 a'}]:[]);
    details.push([data.chat.title,first.query,first.status,first.responseBlocks]);
  }
  assert.equal((await byId.DELETE(request,ctx('b'))).status,200);
  assert.equal((await byId.GET(request,ctx('b'))).status,404);
  assert.equal((await chatStore.listMessages('b')).length,0);
  fs.writeFileSync(process.env.VANE_CASE_RECEIPT!,JSON.stringify(details));
}
main().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1)});
