import { and, eq, gt } from 'drizzle-orm';
import { chats, messages } from './schema';
import { matrixOneChatStore } from './matrixone-chat-store';
export type Chat = typeof chats.$inferSelect;
export type Message = typeof messages.$inferSelect;
export type NewChat = typeof chats.$inferInsert;
export type NewMessage = typeof messages.$inferInsert;

async function sqlite() { return (await import('./index')).default; }

const sqliteChatStore = {
  async list() { return (await sqlite()).query.chats.findMany(); },
  async find(id: string) { return (await sqlite()).query.chats.findFirst({where:eq(chats.id,id)}); },
  async create(row: NewChat) { await (await sqlite()).insert(chats).values(row); },
  async listMessages(id: string) { return (await sqlite()).query.messages.findMany({where:eq(messages.chatId,id)}); },
  async findMessage(chatId: string,messageId: string) {
    return (await sqlite()).query.messages.findFirst({where:and(eq(messages.chatId,chatId),eq(messages.messageId,messageId))});
  },
  async addMessage(row: NewMessage) { await (await sqlite()).insert(messages).values(row); },
  async resetMessage(chatId: string,messageId: string,id: number,backendId: string) {
    const db=await sqlite();
    db.transaction(tx=>{
      tx.delete(messages).where(and(eq(messages.chatId,chatId),gt(messages.id,id))).run();
      tx.update(messages).set({status:'answering',backendId,responseBlocks:[]}).where(and(eq(messages.chatId,chatId),eq(messages.messageId,messageId))).run();
    });
  },
  async complete(chatId: string,messageId: string,blocks: Message['responseBlocks']) {
    await (await sqlite()).update(messages).set({status:'completed',responseBlocks:blocks}).where(and(eq(messages.chatId,chatId),eq(messages.messageId,messageId)));
  },
  async remove(id: string) {
    (await sqlite()).transaction(tx=>{
      tx.delete(messages).where(eq(messages.chatId,id)).run();
      tx.delete(chats).where(eq(chats.id,id)).run();
    });
  },
};
export const chatStore: typeof sqliteChatStore = process.env.VANE_MATRIXONE_URL ? matrixOneChatStore(process.env.VANE_MATRIXONE_URL) : sqliteChatStore;
