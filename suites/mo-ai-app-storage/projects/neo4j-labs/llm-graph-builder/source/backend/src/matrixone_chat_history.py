"""Relational storage for the chat window returned by the graph builder's QA API."""
import hashlib
import json
from functools import lru_cache

from langchain_core.chat_history import BaseChatMessageHistory
from langchain_core.messages import messages_from_dict
from sqlalchemy import create_engine, text

@lru_cache(maxsize=4)
def history_engine(url):
    engine = create_engine(url, pool_pre_ping=True)
    with engine.begin() as db:
        db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS graph_builder_chat_messages (
            sequence_id BIGINT AUTO_INCREMENT PRIMARY KEY, scope_id CHAR(64) NOT NULL,
            session_id VARCHAR(64) NOT NULL, role VARCHAR(32) NOT NULL, content LONGTEXT NOT NULL,
            INDEX chat_tail(scope_id,session_id,sequence_id))""")
    return engine

class MatrixOneChatHistory(BaseChatMessageHistory):
    def __init__(self, url, graph_uri, database, session_id):
        self.engine = history_engine(url)
        self.scope = hashlib.sha256(json.dumps([graph_uri, database]).encode()).hexdigest()
        self.params = {"scope": self.scope, "session": session_id}

    @property
    def messages(self):
        # Neo4jChatMessageHistory's default window traverses up to six NEXT edges.
        with self.engine.connect() as db:
            rows = db.execute(text("""SELECT role,content FROM graph_builder_chat_messages
                WHERE scope_id=:scope AND session_id=:session ORDER BY sequence_id DESC LIMIT 7"""), self.params).all()
        return messages_from_dict([{"type": role, "data": {"content": json.loads(content)}}
                                   for role, content in reversed(rows)])

    def add_message(self, message):
        with self.engine.begin() as db:
            db.execute(text("""INSERT INTO graph_builder_chat_messages(scope_id,session_id,role,content)
                VALUES(:scope,:session,:role,:content)"""), {**self.params,"role":message.type,
                "content":json.dumps(message.content, ensure_ascii=False)})

    def clear(self):
        with self.engine.begin() as db:
            db.execute(text("DELETE FROM graph_builder_chat_messages WHERE scope_id=:scope AND session_id=:session"), self.params)
