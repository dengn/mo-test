from langchain_community.chat_message_histories import SQLChatMessageHistory
from langchain_core.messages import trim_messages
from sqlalchemy.ext.asyncio import create_async_engine

import os
from sqlalchemy.pool import NullPool
async_engine = create_async_engine(os.getenv("X50_URL","sqlite+aiosqlite:///memory.db").replace("mysql+pymysql:","mysql+asyncmy:"), poolclass=NullPool)

def get_session_history(session_id):
    return SQLChatMessageHistory(session_id, connection=async_engine)

trimmer = trim_messages(strategy="last", max_tokens=10, token_counter=len)