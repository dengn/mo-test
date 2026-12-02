import { createPool } from 'mysql2/promise';
import { randomUUID } from 'node:crypto';
import { resolveTenantScope, tenantFilter, stampTenantOnDocument } from '~/tenant/policy';
import { FAVORITE_ITEM_TYPES, type ToolFavoriteMethods } from '~/types/favorite';

export function createMatrixOneFavoriteMethods(url: string, maximum: number): ToolFavoriteMethods {
  const db=createPool(url);
  const schema=db.query(`CREATE TABLE IF NOT EXISTS tool_favorites (
    user_id CHAR(24), item_type VARCHAR(32), item_id VARCHAR(256), tenant_id VARCHAR(256),
    token CHAR(36), created_at DATETIME(6) NOT NULL, PRIMARY KEY(user_id,item_type,item_id))`);
  const scope=()=>tenantFilter(resolveTenantScope('Query'))?.tenantId ?? null;
  const visible='user_id=? AND (? IS NULL OR tenant_id=?)';
  function userKey(value:unknown) {
    const s=String(value).toLowerCase();
    if(!/^[0-9a-f]{24}$/.test(s))throw new Error('Invalid favorite user ID');
    return s;
  }
  return {
    async getToolFavorites(value) {
      await schema;const tenant=scope();
      const [rows]=await db.query('SELECT item_type AS itemType,item_id AS itemId FROM tool_favorites WHERE '+visible+' ORDER BY created_at,token',[userKey(value),tenant,tenant]);
      return rows as {itemType:typeof FAVORITE_ITEM_TYPES[number];itemId:string}[];
    },
    async addToolFavorite({userId,itemType,itemId}) {
      await schema;
      if(!FAVORITE_ITEM_TYPES.includes(itemType) || typeof itemId!=='string' || !itemId.length || itemId.length>256) throw new Error('Invalid favorite item');
      const tenant=scope(),user=userKey(userId);
      const document:{tenantId?:string}={};
      stampTenantOnDocument(resolveTenantScope('Query'),document);
      const conn=await db.getConnection();
      try {
        await conn.beginTransaction();
        const [existing]=await conn.query('SELECT token FROM tool_favorites WHERE '+visible+' AND item_type=? AND item_id=?',[user,tenant,tenant,itemType,itemId]);
        if(Array.isArray(existing) && existing.length){await conn.commit();return {ok:true,added:false};}
        const [counts]=await conn.query('SELECT COUNT(*) AS n FROM tool_favorites WHERE '+visible,[user,tenant,tenant]);
        if(Number((counts as {n:number}[])[0].n)>=maximum)throw Object.assign(new Error('Maximum of '+maximum+' favorites reached'),{code:'MAX_FAVORITES_EXCEEDED',limit:maximum});
        const marker=randomUUID();
        await conn.query('INSERT INTO tool_favorites VALUES (?,?,?,?,?,UTC_TIMESTAMP(6)) ON DUPLICATE KEY UPDATE user_id=VALUES(user_id)',[user,itemType,itemId,document.tenantId ?? null,marker]);
        const [saved]=await conn.query('SELECT token FROM tool_favorites WHERE '+visible+' AND item_type=? AND item_id=?',[user,tenant,tenant,itemType,itemId]);
        await conn.commit();
        return {ok:true,added:(saved as {token:string}[])[0]?.token===marker};
      } catch(e){await conn.rollback();throw e;} finally {conn.release();}
    },
    async removeToolFavorite({userId,itemType,itemId}) {
      await schema;const tenant=scope();
      const [result]=await db.query('DELETE FROM tool_favorites WHERE '+visible+' AND item_type=? AND item_id=?',[userKey(userId),tenant,tenant,itemType,itemId]);
      return {ok:true,removed:(result as {affectedRows:number}).affectedRows>0};
    },
    async deleteUserToolFavorites(value) {
      await schema;const tenant=scope();
      const [result]=await db.query('DELETE FROM tool_favorites WHERE '+visible,[userKey(value),tenant,tenant]);
      return (result as {affectedRows:number}).affectedRows;
    },
  };
}
