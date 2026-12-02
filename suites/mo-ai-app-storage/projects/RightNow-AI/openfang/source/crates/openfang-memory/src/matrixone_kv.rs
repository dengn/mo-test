//! MatrixOne persistence for the per-agent structured key-value API.
use mysql::{prelude::Queryable, Pool};
use openfang_types::agent::AgentId;
use openfang_types::error::{OpenFangError, OpenFangResult};
use serde_json::Value;

#[derive(Clone)]
pub(crate) struct MatrixOneKv(Pool);

fn storage(e: impl std::fmt::Display) -> OpenFangError {
    OpenFangError::Memory(e.to_string())
}

impl MatrixOneKv {
    pub fn open(url: &str) -> OpenFangResult<Self> {
        let pool = Pool::new(url).map_err(storage)?;
        pool.get_conn().map_err(storage)?.query_drop(
            "CREATE TABLE IF NOT EXISTS openfang_kv (agent_id CHAR(36), record_key VARBINARY(2048), payload LONGBLOB NOT NULL, version BIGINT NOT NULL, PRIMARY KEY(agent_id,record_key))"
        ).map_err(storage)?;
        Ok(Self(pool))
    }

    pub fn get(&self, agent: AgentId, key: &str) -> OpenFangResult<Option<Value>> {
        let payload: Option<Vec<u8>> = self.0.get_conn().map_err(storage)?.exec_first(
            "SELECT payload FROM openfang_kv WHERE agent_id=? AND record_key=?",
            (agent.0.to_string(), key.as_bytes()),
        ).map_err(storage)?;
        payload.map(|bytes| serde_json::from_slice(&bytes).map_err(storage)).transpose()
    }

    pub fn set(&self, agent: AgentId, key: &str, value: &Value) -> OpenFangResult<()> {
        self.0.get_conn().map_err(storage)?.exec_drop(
            "INSERT INTO openfang_kv VALUES (?,?,?,1) ON DUPLICATE KEY UPDATE payload=VALUES(payload),version=version+1",
            (agent.0.to_string(),key.as_bytes(),serde_json::to_vec(value).map_err(storage)?),
        ).map_err(storage)
    }

    pub fn delete(&self, agent: AgentId, key: &str) -> OpenFangResult<()> {
        self.0.get_conn().map_err(storage)?.exec_drop(
            "DELETE FROM openfang_kv WHERE agent_id=? AND record_key=?",
            (agent.0.to_string(), key.as_bytes()),
        ).map_err(storage)
    }

    pub fn list(&self, agent: AgentId) -> OpenFangResult<Vec<(String, Value)>> {
        let rows: Vec<(String, Vec<u8>)> = self.0.get_conn().map_err(storage)?.exec(
            "SELECT record_key,payload FROM openfang_kv WHERE agent_id=? ORDER BY record_key",
            (agent.0.to_string(),),
        ).map_err(storage)?;
        rows.into_iter().map(|(key,raw)| Ok((key,serde_json::from_slice(&raw).map_err(storage)?))).collect()
    }
}
