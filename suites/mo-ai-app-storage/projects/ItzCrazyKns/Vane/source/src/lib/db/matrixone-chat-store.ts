import mysql, { type PoolConnection, type RowDataPacket } from 'mysql2/promise';
import type { Chat, Message, NewChat, NewMessage } from './chat-store';

const schema = [
  "CREATE TABLE IF NOT EXISTS chats (id VARCHAR(1024) PRIMARY KEY, title LONGTEXT NOT NULL, createdAt VARCHAR(64) NOT NULL, sources JSON DEFAULT ('[]'), files JSON DEFAULT ('[]'))",
  "CREATE TABLE IF NOT EXISTS messages (id BIGINT PRIMARY KEY AUTO_INCREMENT, messageId VARCHAR(1024) NOT NULL, chatId VARCHAR(1024) NOT NULL, backendId TEXT NOT NULL, `query` LONGTEXT NOT NULL, createdAt VARCHAR(64) NOT NULL, responseBlocks JSON DEFAULT ('[]'), status VARCHAR(32) DEFAULT 'answering', INDEX ix_chat_message (chatId,messageId))",
];

export function matrixOneChatStore(url: string) {
  const pool = mysql.createPool(url);
  let ready: Promise<void> | undefined;
  async function initialize() {
    const [rows]=await pool.query<RowDataPacket[]>('SELECT VERSION() AS version');
    if (!String(rows[0].version).toLowerCase().includes('matrixone')) throw Error('Expected MatrixOne for chat storage');
    for (const sql of schema) await pool.query(sql);
  }
  async function initialized() {
    ready ??= initialize().catch(error=>{ready=undefined;throw error;});
    await ready;
  }
  const publicNames: Record<string, string> = {
    messageid: 'messageId', chatid: 'chatId', backendid: 'backendId',
    createdat: 'createdAt', responseblocks: 'responseBlocks',
  };
  async function select<T>(sql: string,args: (string|number)[] = []) {
    await initialized();
    const [rows]=await pool.query<RowDataPacket[]>(sql,args);
    return rows.map(row => Object.fromEntries(
      Object.entries(row).map(([name, value]) => [publicNames[name] ?? name, value])
    )) as T[];
  }
  async function transaction(operation: (conn: PoolConnection)=>Promise<void>) {
    await initialized();
    const conn=await pool.getConnection();
    try {await conn.beginTransaction(); await operation(conn); await conn.commit();}
    catch(error){await conn.rollback();throw error;}
    finally{conn.release();}
  }
  return {
    list: ()=>select<Chat>('SELECT * FROM chats ORDER BY createdAt,id'),
    async find(id:string){return (await select<Chat>('SELECT * FROM chats WHERE id=?',[id]))[0];},
    async create(row:NewChat){
      await initialized();
      await pool.query('INSERT INTO chats(id,title,createdAt,sources,files) VALUES(?,?,?,?,?)',[row.id,row.title,row.createdAt,JSON.stringify(row.sources??[]),JSON.stringify(row.files??[])]);
    },
    listMessages: (id:string)=>select<Message>('SELECT * FROM messages WHERE chatId=? ORDER BY id',[id]),
    async findMessage(chatId:string,messageId:string){return (await select<Message>('SELECT * FROM messages WHERE chatId=? AND messageId=? ORDER BY id LIMIT 1',[chatId,messageId]))[0];},
    async addMessage(row:NewMessage){
      await initialized();
      await pool.query('INSERT INTO messages(messageId,chatId,backendId,`query`,createdAt,responseBlocks,status) VALUES(?,?,?,?,?,?,?)',[row.messageId,row.chatId,row.backendId,row.query,row.createdAt,JSON.stringify(row.responseBlocks??[]),row.status??'answering']);
    },
    async resetMessage(chatId:string,messageId:string,id:number,backendId:string){
      await transaction(async conn=>{
        await conn.query('DELETE FROM messages WHERE chatId=? AND id>?',[chatId,id]);
        await conn.query("UPDATE messages SET status='answering',backendId=?,responseBlocks='[]' WHERE chatId=? AND messageId=?",[backendId,chatId,messageId]);
      });
    },
    async complete(chatId:string,messageId:string,blocks:Message['responseBlocks']){
      await initialized();await pool.query("UPDATE messages SET status='completed',responseBlocks=? WHERE chatId=? AND messageId=?",[JSON.stringify(blocks),chatId,messageId]);
    },
    async remove(id:string){await transaction(async conn=>{
      await conn.query('DELETE FROM messages WHERE chatId=?',[id]);
      await conn.query('DELETE FROM chats WHERE id=?',[id]);
    });},
  };
}
