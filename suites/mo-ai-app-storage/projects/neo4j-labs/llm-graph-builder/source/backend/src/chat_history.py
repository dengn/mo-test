import hashlib
import logging
import os
from langchain_neo4j import Neo4jChatMessageHistory

def get_chat_history(graph, email, uri):
    """
    Retrieves the persisted chat history for the requesting user's fixed session.
    """
    try:
        session_id = get_user_session_id(email, uri)
        print(f"session Id {session_id} to get chat history")
        history = create_neo4j_chat_message_history(graph, session_id, email, uri)
        messages = [
            {"role": message.type, "content": message.content}
            for message in history.messages
        ]
        return {
            "session_id": session_id,
            "messages": messages,
            "user": "chatbot"
        }

    except Exception as e:
        logging.error(f"Error retrieving chat history: {e}")
        return {
            "session_id": "",
            "messages": [],
            "user": "chatbot"
        }


def clear_chat_history(graph, email, uri):
    session_id = get_user_session_id(email, uri)
    print(f"session Id from DB {session_id}")
    try:
        history = create_neo4j_chat_message_history(graph, session_id, email, uri)
        history.clear()

        return {
            "session_id": session_id,
            "message": "The chat history has been cleared.",
            "user": "chatbot"
        }

    except Exception as e:
        logging.error(f"Error clearing chat history for session {session_id}: {e}")
        return {
            "session_id": session_id,
            "message": "Failed to clear chat history.",
            "user": "chatbot"
        }


def get_user_session_id(email, uri):
    """
    Returns a chat session ID that is fixed for a given user, identified by
    email (when available) or db_url, so each user has exactly one session.
    """
    normalized_email = (email or "").strip().lower() or None
    normalized_db_url = (uri or "").strip() or None
    identity = normalized_email or normalized_db_url
    if not identity:
        raise ValueError("Either email or db_url must be provided to determine a session ID.")
    return hashlib.md5(identity.encode()).hexdigest()


def create_neo4j_chat_message_history(graph, session_id, email=None, uri=None):
    """
    Creates and returns a Neo4jChatMessageHistory instance backed by the
    user's own graph database, associated with the requesting user.
    """
    try:
        if url := os.environ.get("GRAPH_BUILDER_MATRIXONE_HISTORY_URL"):
            from src.matrixone_chat_history import MatrixOneChatHistory
            return MatrixOneChatHistory(url, (uri or "").strip(), getattr(graph, "_database", "neo4j"), session_id)
        history = Neo4jChatMessageHistory(graph=graph, session_id=session_id)

        normalized_email = (email or "").strip().lower() or None
        normalized_db_url = (uri or "").strip() or None
        match_label, match_value = ("email", normalized_email) if normalized_email else ("db_url", normalized_db_url)
        graph.query(
            f"""
            MATCH (s:Session {{id: $session_id}})
            MERGE (u:User {{{match_label}: $match_value}})
            MERGE (u)-[:HAS_SESSION]->(s)
            """,
            {"session_id": session_id, "match_value": match_value}
        )

        return history

    except Exception as e:
        logging.error(f"Error creating Neo4jChatMessageHistory: {e}")
        raise
