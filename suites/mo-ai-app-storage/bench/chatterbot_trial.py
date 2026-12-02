import json
from pathlib import Path
import sys

import pymysql
from chatterbot import ChatBot
from chatterbot.trainers import ListTrainer

ROOT=Path(__file__).resolve().parents[1]
def run(name):
    assert name.startswith("chat_main_") and name.replace("_","").isalnum()
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as c,c.cursor() as cur:
        cur.execute(f"CREATE DATABASE `{name}`")
    out=ROOT/"results"/name
    out.mkdir();results=[]
    for uri in (f"sqlite:///{out}/original.db",f"matrixone+pymysql://root:111@127.0.0.1:16001/{name}"):
        opts=dict(database_uri=uri,storage_adapter="chatterbot.storage.SQLStorageAdapter",logic_adapters=["chatterbot.logic.BestMatch"],read_only=True)
        bot=ChatBot("MO test",**opts)
        qa=[("Name a primary color.","Blue."),("How many legs does a spider have?","Eight."),("What does a bee make?","Honey.")]
        trainer=ListTrainer(bot,show_training_progress=False)
        for q,a in qa:trainer.train([q,a])
        replies=[str(bot.get_response(q)) for q,a in qa]
        assert replies==[a for q,a in qa],replies
        bot.storage.close()
        cold=ChatBot("MO test",**opts)
        again=[str(cold.get_response(q)) for q,a in qa]
        assert again==replies
        rows=[dict(text=s.text,search_text=s.search_text,in_response_to=s.in_response_to) for s in cold.storage.filter()]
        results.append({"answers":replies,"training":sorted(rows,key=lambda v:v["text"])})
        cold.storage.close()
    assert results[0]==results[1]
    (out/"comparison.json").write_text(json.dumps(results,indent=2))

if __name__=="__main__":run(sys.argv[1])
