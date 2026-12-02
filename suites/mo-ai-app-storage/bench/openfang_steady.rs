use openfang_memory::MemorySubstrate;
use openfang_types::agent::AgentId;
use serde_json::{json,Value};
use std::{env,io::{self,BufRead,Write},path::Path};

fn main() -> Result<(),Box<dyn std::error::Error>> {
    let store=MemorySubstrate::open(Path::new(&env::args().nth(1).unwrap()),0.1,&Default::default())?;
    let agent=AgentId::from_string("local-knowledge");
    let mut stdout=io::stdout().lock();
    for input in io::stdin().lock().lines(){
        let (seq,op,id):(u64,String,i64)=serde_json::from_str(&input?)?;
        let key=format!("summary-{id}");
        let value=json!({"sequence":id,"text":format!("本地摘要 {id} 🪶")});
        let res:Result<(),String>=if op=="write" {
            store.structured_set(agent,&key,value).map_err(|e|e.to_string())
        }else{
            store.structured_get(agent,&key).map_err(|e|e.to_string()).and_then(|v|
                if v==Some(value){Ok(())}else{Err(format!("incorrect value for {key}"))})
        };
        let msg:Value=match res{Ok(())=>json!([seq,true]),Err(e)=>json!([seq,false,e])};
        writeln!(stdout,"MO_BENCH {msg}")?;stdout.flush()?;
    }
    Ok(())
}
