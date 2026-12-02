"""Local MatrixOne implementation of the four encrypted OAuth persistence operations."""
from contextlib import contextmanager
from urllib.parse import unquote, urlsplit
import pymysql

class MatrixOneTokenDAL:
    def __init__(self, url: str, account: str) -> None:
        cfg=urlsplit(url)
        if not account or cfg.scheme not in {"matrixone", "mysql", "matrixone+pymysql"} or not cfg.path.strip("/"):
            raise ValueError("A MatrixOne database and Holmes account ID are required")
        self.account=account
        self.params=dict(host=cfg.hostname,port=cfg.port or 6001,user=unquote(cfg.username or ""),
                         password=unquote(cfg.password or ""),database=unquote(cfg.path[1:]),charset="utf8mb4",
                         autocommit=True,cursorclass=pymysql.cursors.DictCursor)
        with self.cursor() as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS holmes_oauth_tokens (
                        account_id VARCHAR(255), provider_name VARCHAR(255), signing_key_hash CHAR(64),
                        user_id VARCHAR(255), encrypted_token TEXT NOT NULL, token_expiry VARCHAR(64),
                        PRIMARY KEY(account_id,provider_name,signing_key_hash,user_id))""")

    @contextmanager
    def cursor(self):
        with pymysql.connect(**self.params) as connection, connection.cursor() as cursor:
            yield cursor

    def get_oauth_token(self, provider_name, user_id, signing_key_hash):
        if not user_id:return None
        with self.cursor() as cur:
            cur.execute("""SELECT encrypted_token,token_expiry FROM holmes_oauth_tokens
                        WHERE account_id=%s AND provider_name=%s AND user_id=%s AND signing_key_hash=%s""",
                        (self.account,provider_name,user_id,signing_key_hash))
            return cur.fetchone()

    def upsert_oauth_token(self, provider_name, encrypted_token, signing_key_hash, token_expiry=None, user_id=None):
        if not user_id:raise ValueError("Missing OAuth token owner")
        with self.cursor() as cur:
            cur.execute("""INSERT INTO holmes_oauth_tokens VALUES (%s,%s,%s,%s,%s,%s)
                        ON DUPLICATE KEY UPDATE encrypted_token=VALUES(encrypted_token),token_expiry=VALUES(token_expiry)""",
                        (self.account,provider_name,signing_key_hash,user_id,encrypted_token,token_expiry))
        return True

    def delete_oauth_token(self, provider_name, user_id, signing_key_hash):
        with self.cursor() as cur:
            cur.execute("""DELETE FROM holmes_oauth_tokens
                        WHERE account_id=%s AND provider_name=%s AND user_id=%s AND signing_key_hash=%s""",
                        (self.account,provider_name,user_id,signing_key_hash))

    def get_all_oauth_tokens_for_cluster(self, signing_key_hash):
        with self.cursor() as cur:
            cur.execute("""SELECT provider_name,user_id,encrypted_token,token_expiry FROM holmes_oauth_tokens
                        WHERE account_id=%s AND signing_key_hash=%s""",(self.account,signing_key_hash))
            return cur.fetchall()
