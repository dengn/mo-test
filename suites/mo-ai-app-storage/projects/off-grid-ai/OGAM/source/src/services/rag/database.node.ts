// Node-side SQLite and MatrixOne connections for the public knowledge-document repository.
import { createRequire } from 'node:module';
import { RagDatabase, type RagConnection } from './database';
const requireFromHere=createRequire(import.meta.url);

export function openKnowledgeDatabase(target: URL): RagDatabase {
  if (target.protocol === 'file:') {
    const { DatabaseSync }=requireFromHere('node:sqlite');
    const db=new DatabaseSync(decodeURIComponent(target.pathname));
    return new RagDatabase(()=>({
      getDbPath:()=>target.pathname,
      executeSync(sql:string,params:unknown[]=[]) {
        const statement=db.prepare(sql);
        if (/^\s*(SELECT|WITH|PRAGMA)\b/i.test(sql))return {rows:statement.all(...params)};
        const result=statement.run(...params);
        return {rows:[],insertId:Number(result.lastInsertRowid),rowsAffected:Number(result.changes)};
      },
    } as RagConnection));
  }
  if(target.protocol!=='matrixone:')throw new Error('Expected a local SQLite file or MatrixOne endpoint');
  const SyncMysql=requireFromHere('sync-mysql');
  const db=new SyncMysql({host:target.hostname,port:Number(target.port||6001),
    user:decodeURIComponent(target.username),password:decodeURIComponent(target.password),database:decodeURIComponent(target.pathname.slice(1)),charset:'UTF8MB4'});
  return new RagDatabase(()=>({
    getDbPath:()=>null,
    executeSync(sql:string,params:unknown[]=[]) {
      const result=db.query(sql,params);
      return Array.isArray(result) ? {rows:result} : {rows:[],insertId:result.insertId,rowsAffected:result.affectedRows};
    },
  } as RagConnection),'matrixone');
}
