"""MatrixOne durable workflow state and pending-feedback backend."""
import json
from datetime import datetime,timezone

from pydantic import PrivateAttr
from sqlalchemy import create_engine
from .base import FlowPersistence
from .sqlite import SQLiteFlowPersistence, _json_default

class MatrixOneFlowPersistence(FlowPersistence):
    url: str
    _engine = PrivateAttr()

    def __init__(self,url):
        super().__init__(url=url)
        self._engine=create_engine(url,pool_pre_ping=True)
        self.init_db()

    def init_db(self):
        with self._engine.begin() as c:
            if "matrixone" not in c.exec_driver_sql("SELECT VERSION()").scalar_one().lower():
                raise ValueError("CrewAI flow storage expected MatrixOne")
            c.exec_driver_sql("CREATE TABLE IF NOT EXISTS flow_states(id BIGINT PRIMARY KEY AUTO_INCREMENT, flow_uuid VARCHAR(255) NOT NULL, method_name TEXT NOT NULL, saved_at VARCHAR(50) NOT NULL, state_json JSON NOT NULL, INDEX ix_flow_uuid(flow_uuid))")
            c.exec_driver_sql("CREATE TABLE IF NOT EXISTS pending_feedback(flow_uuid VARCHAR(255) PRIMARY KEY, context_json JSON NOT NULL, state_json JSON NOT NULL, created_at VARCHAR(50) NOT NULL)")

    def _save(self,c,uid,name,state):
        obj=SQLiteFlowPersistence._to_state_dict(state)
        encoded=json.dumps(obj,default=_json_default)
        now=datetime.now(timezone.utc).isoformat()
        c.exec_driver_sql("INSERT INTO flow_states(flow_uuid,method_name,saved_at,state_json) VALUES (%s,%s,%s,%s)",(uid,name,now,encoded))
        return now,encoded

    def save_state(self, flow_uuid, method_name, state_data):
        with self._engine.begin() as c:self._save(c,flow_uuid,method_name,state_data)

    def _read(self,uuid,record=None):
        with self._engine.connect() as c:
            if record is None:
                row=c.exec_driver_sql("SELECT state_json FROM flow_states WHERE flow_uuid=%s ORDER BY id DESC LIMIT 1",(uuid,)).scalar()
            else:
                row=c.exec_driver_sql("SELECT state_json FROM flow_states WHERE flow_uuid=%s AND id=%s",(uuid,record)).scalar()
            return json.loads(row) if row is not None else None

    def load_state(self,flow_uuid):
        return self._read(flow_uuid)

    def load_state_from_history(self,flow_uuid,record_id):
        return self._read(flow_uuid,record_id)

    def save_pending_feedback(self,flow_uuid,context,state_data):
        with self._engine.begin() as c:
            now,encoded=self._save(c,flow_uuid,context.method_name,state_data)
            c.exec_driver_sql("INSERT INTO pending_feedback VALUES (%s,%s,%s,%s) ON DUPLICATE KEY UPDATE context_json=VALUES(context_json),state_json=VALUES(state_json),created_at=VALUES(created_at)",(flow_uuid,json.dumps(context.to_dict(),default=_json_default),encoded,now))

    def load_pending_feedback(self,flow_uuid):
        from crewai.flow.async_feedback.types import PendingFeedbackContext
        with self._engine.connect() as c:
            row=c.exec_driver_sql("SELECT state_json,context_json FROM pending_feedback WHERE flow_uuid=%s",(flow_uuid,)).first()
            return (json.loads(row[0]),PendingFeedbackContext.from_dict(json.loads(row[1]))) if row else None

    def clear_pending_feedback(self,flow_uuid):
        with self._engine.begin() as c:c.exec_driver_sql("DELETE FROM pending_feedback WHERE flow_uuid=%s",(flow_uuid,))
