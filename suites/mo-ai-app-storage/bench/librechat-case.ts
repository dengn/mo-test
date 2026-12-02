import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import mongoose from 'mongoose';
import {createToolFavoriteModel} from '~/models/favorite';
import {createToolFavoriteMethods} from '~/methods/favorite';
import {tenantStorage} from '~/config/tenantContext';
async function main(){
  if(!process.env.LIBRECHAT_MATRIXONE_FAVORITES_URL){
    await mongoose.connect(process.env.LOCAL_MONGODB_URL!);
    await createToolFavoriteModel(mongoose).init();
  }
  const repo=createToolFavoriteMethods(mongoose);
  const a='000000000000000000000001',b='000000000000000000000002';
  const item=(userId:string,itemId:string)=>({userId,itemId,itemType:'skill' as const});
  const inOrg=(tenantId:string,fn:()=>Promise<any>)=>tenantStorage.run({tenantId},fn);
  if(process.argv[2]==='warm'){
    await inOrg('red',async()=>{
      assert.deepEqual(await repo.addToolFavorite(item(a,'总结')),{ok:true,added:true});
      assert.deepEqual(await repo.addToolFavorite(item(a,'总结')),{ok:true,added:false});
      await repo.addToolFavorite(item(a,'旧'));
      assert.deepEqual(await repo.removeToolFavorite(item(a,'旧')),{ok:true,removed:true});
    });
    await inOrg('blue',async()=>{await repo.addToolFavorite(item(b,'总结'));});
  }else{
    const red=await inOrg('red',async()=>repo.getToolFavorites(a)),blue=await inOrg('blue',async()=>repo.getToolFavorites(b));
    assert.deepEqual(red,[{itemType:'skill',itemId:'总结'}]);assert.deepEqual(blue,red);
    assert.deepEqual(await inOrg('blue',async()=>repo.getToolFavorites(a)),[]);
    writeFileSync(process.env.LIBRECHAT_RECEIPT!,JSON.stringify({red,blue}));
  }
  await mongoose.disconnect();
}
main().then(()=>process.exit(0)).catch(e=>{console.error(e);process.exit(1)});
