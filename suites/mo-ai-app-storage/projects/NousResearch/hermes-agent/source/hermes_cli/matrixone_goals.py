"""Profile-scoped durable goal metadata for shared MatrixOne deployments."""
from functools import lru_cache
from sqlalchemy import create_engine

class GoalMetadata:
    def __init__(self,url,profile):
        self.engine=create_engine(url,pool_pre_ping=True)
        self.profile=profile
        with self.engine.begin() as conn:
            if "matrixone" not in conn.exec_driver_sql("SELECT VERSION()").scalar_one().lower():
                raise ValueError("Expected MatrixOne for goal storage")
            conn.exec_driver_sql("CREATE TABLE IF NOT EXISTS hermes_goals (profile VARCHAR(512),meta_key VARCHAR(512),value LONGTEXT NOT NULL,PRIMARY KEY(profile,meta_key))")

    def get(self,key):
        with self.engine.connect() as conn:
            return conn.exec_driver_sql("SELECT value FROM hermes_goals WHERE profile=%s AND meta_key=%s",(self.profile,key)).scalar()

    def set(self,key,value):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO hermes_goals VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE value=VALUES(value)",(self.profile,key,value))

@lru_cache(maxsize=16)
def goal_metadata(url,profile):
    return GoalMetadata(url,profile)
