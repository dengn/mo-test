use openfang_memory::MemorySubstrate;
use openfang_types::agent::AgentId;
use serde_json::json;
use std::{env,fs,path::Path};

fn main() -> Result<(),Box<dyn std::error::Error>> {
    let args: Vec<String>=env::args().collect();
    let store=MemorySubstrate::open(Path::new(&args[2]), 0.1, &Default::default())?;
    let a=AgentId::from_string("local-a");
    let b=AgentId::from_string("local-b");
    if args[1]=="warm" {
        store.structured_set(a,"progress",json!({"done":[1]}))?;
        store.structured_set(a,"progress",json!({"done":[1,2],"title":"总结 🪶"}))?;
        store.structured_set(a,"discard",json!(true))?;
        store.structured_delete(a,"discard")?;
        store.structured_set(b,"progress",json!({"done":[]}))?;
    } else {
        let entries=store.list_kv(a)?;
        assert_eq!(entries,vec![("progress".into(),json!({"done":[1,2],"title":"总结 🪶"}))]);
        assert_eq!(store.structured_get(a,"discard")?,None);
        let other=store.structured_get(b,"progress")?;
        assert_eq!(other,Some(json!({"done":[]})));
        fs::write(&args[3],serde_json::to_vec(&json!({"first":entries,"other":other}))?)?;
    }
    Ok(())
}
