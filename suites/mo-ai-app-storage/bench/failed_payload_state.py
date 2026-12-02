"""Inspect the isolated application database after the client reports a rejected field write."""
import hashlib
import json
from pathlib import Path
import re
import sys

import pymysql
from component_trial import dump

def inspect(database,project,inspect_keys=False):
    if not re.fullmatch(r"sweep_size_[a-z0-9_]+",database):
        raise ValueError(database)
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",database=database) as db,db.cursor() as cursor:
        cursor.execute("SHOW FULL TABLES")
        tables=[name for name,kind in cursor.fetchall() if kind.upper()=="BASE TABLE"]
        counts={}
        for table in sorted(tables):
            cursor.execute("SELECT COUNT(*) FROM `"+table.replace("`","``")+"`")
            counts[table]=int(cursor.fetchone()[0])
        result=dict(database=database,physical_connection_id=db.thread_id(),table_rows=counts)
        if not inspect_keys:return result
        if project=="openclaw":
            cursor.execute("SELECT id,status,finished_at_ms,OCTET_LENGTH(stats_json) FROM team_reports_runs ORDER BY id")
            records=[dict(id=key,status=status,finished_at_ms=finished,stats_bytes=size) for key,status,finished,size in cursor]
            result["report_runs"]=records
            result["rejected_key_state"]=next((r["status"] for r in records if r["id"]=="record-0"),"absent")
        elif project=="chatui":
            viewer_keys={hashlib.sha256(("session:record-"+str(i)).encode()).hexdigest():i for i in (-1,0)}
            cursor.execute("SELECT owner_key,OCTET_LENGTH(document) FROM chat_user_settings ORDER BY owner_key")
            records=[dict(fixture_key=viewer_keys.get(key),document_bytes=size) for key,size in cursor]
            result["settings"]=records
            result["rejected_key_state"]="present" if any(r["fixture_key"]==0 for r in records) else "absent"
        elif project=="futureagi":
            cursor.execute("SELECT user_prompt,OCTET_LENGTH(ai_prompt) FROM model_hub_promptchecker ORDER BY user_prompt")
            records=[dict(user_prompt=key,ai_prompt_bytes=size) for key,size in cursor]
            result["prompt_checks"]=records
            result["rejected_key_state"]="present" if any(r["user_prompt"]=="0" for r in records) else "absent"
        elif project=="langtrace":
            cursor.execute("SELECT p.id,s.id,t.id,OCTET_LENGTH(s.name),OCTET_LENGTH(t.value) FROM Project p LEFT JOIN Promptset s ON s.projectId=p.id LEFT JOIN Prompt t ON t.promptsetId=s.id WHERE p.id IN ('record--1','record-0') ORDER BY p.id")
            result["prompt_groups"]=[dict(project_id=p,promptset_id=s,prompt_id=t,name_bytes=n,value_bytes=v) for p,s,t,n,v in cursor]
            failed=next((r for r in result["prompt_groups"] if r["project_id"]=="record-0"),None)
            result["rejected_key_state"]="absent" if failed is None else ("project only" if failed["promptset_id"] is None else "promptset exists")
        return result

if __name__=="__main__":
    out=Path(__file__).resolve().parents[1]/"results"
    for proof in sorted(out.glob("sweep_size_*/payload.json")):
        info=json.loads(proof.read_text())
        output=proof.with_name("after-rejection.json")
        if info["write_ack"] or info.get("cold_verified") or not info.get("error") or output.exists():continue
        errors=proof.with_name("after-rejection-errors.json")
        previous=json.loads(errors.read_text()) if errors.exists() else []
        if len(previous)>=3:continue
        try:dump(output,inspect(proof.parent.name,info["project"],True))
        except (pymysql.MySQLError,OSError,ValueError) as exc:
            dump(errors,previous+[str(exc)])
