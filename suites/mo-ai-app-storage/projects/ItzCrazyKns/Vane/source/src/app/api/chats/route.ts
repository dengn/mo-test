import {chatStore} from '@/lib/db/chat-store';

export const GET = async (req: Request) => {
  try {
    let chats = await chatStore.list();
    chats = chats.reverse();
    return Response.json({ chats: chats }, { status: 200 });
  } catch (err) {
    console.error('Error in getting chats: ', err);
    return Response.json(
      { message: 'An error has occurred.' },
      { status: 500 },
    );
  }
};
