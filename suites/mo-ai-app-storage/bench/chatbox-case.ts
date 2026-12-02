import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import {openImageHistory} from './src/renderer/storage/image-history.node';
async function main(){
  const api=openImageHistory(new URL(process.env.CHATBOX_TEST_URL!));
  await api.initialize();
  if(process.argv[2]==='warm'){
    for(const [id,createdAt] of [['parent',100],['child',200],['discard',300]] as const){
      await api.create({id,prompt:'本地图片样本 '+id,createdAt,referenceImages:['ref'],generatedImages:[],model:{provider:'offline',modelId:'fixture'},status:'pending',parentIds:id==='child'?['parent']:[]});
    }
    const saved=await api.update('child',{status:'done',taskId:'task-1',generatedImages:['img-1'],generatedImageThumbnails:['thumb-1'],source:{type:'chatbox_cli',sessionId:'s',toolCallId:'t'}});
    assert.equal(saved?.status,'done');
    await api.delete('discard');
  } else {
    const first=await api.getPage(0,1),last=await api.getPage(1,1);
    assert.deepEqual([first.total,first.nextCursor,last.nextCursor,await api.getTotal()],[2,1,null,2]);
    const c=await api.getById('child');
    assert.equal(await api.getById('discard'),null);
    const result={order:[first.items[0].id,last.items[0].id],images:c?.generatedImages,thumbs:c?.generatedImageThumbnails,parent:c?.parentIds,task:c?.taskId,source:c?.source};
    assert.deepEqual(result,{order:['child','parent'],images:['img-1'],thumbs:['thumb-1'],parent:['parent'],task:'task-1',source:{type:'chatbox_cli',sessionId:'s',toolCallId:'t'}});
    writeFileSync(process.env.CHATBOX_RECEIPT!,JSON.stringify(result));
  }
}
main().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1)});
