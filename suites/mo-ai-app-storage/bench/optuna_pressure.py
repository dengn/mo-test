"""Load Optuna's RDBStorage and check the final study through a fresh storage instance."""
import concurrent.futures
import itertools
import json
import math
import os
from pathlib import Path
import sys
import threading
import time

import optuna
from optuna.trial import TrialState
from optuna_trial import provision, storage

root=Path(__file__).resolve().parents[1]
def frozen(t):
    return dict(number=t.number,id=t._trial_id,state=t.state.name,values=t.values,params=t.params,
                distributions={k:optuna.distributions.distribution_to_json(v) for k,v in t.distributions.items()},
                user=t.user_attrs,system=t.system_attrs,intermediate=t.intermediate_values,
                start=t.datetime_start.isoformat(),complete=t.datetime_complete.isoformat() if t.datetime_complete else None)

def test(name):
    out=root/"results"/name
    out.mkdir()
    provision(name)
    optuna.logging.set_verbosity(optuna.logging.ERROR)
    s=storage(name)
    study=optuna.create_study(storage=s,study_name="main-逐档",direction="minimize")
    for i in range(128):
        t=study.ask(); t.set_user_attr("seed",i)
        study.tell(t,float(i))
    seeds=study.trials
    serial=itertools.count()
    expected={t._trial_id:frozen(t) for t in seeds}
    phases=[]
    with (out/"receipts.jsonl").open("x",buffering=1) as f:
        lock=threading.Lock()
        def record(obj):
            with lock:f.write(json.dumps(obj,ensure_ascii=False)+"\n")
        for profile in ("get-trial","ask-report-tell","list-all","mixed"):
            best=0;stalled=0
            for width in (1,4,8,16,32,64,128,256):
                lat=[];errors=[]
                barrier=threading.Barrier(width+1)
                end=[0.]
                def worker():
                    barrier.wait()
                    while time.monotonic()<end[0]:
                        seq=next(serial);start=time.perf_counter()
                        method=("get-trial","ask-report-tell","list-all")[seq%3] if profile=="mixed" else profile
                        record(dict(event="intent",seq=seq,method=method))
                        try:
                            if method=="get-trial":
                                key=seeds[seq%128]._trial_id
                                assert frozen(s.get_trial(key))==expected[key]
                            elif method=="ask-report-tell":
                                t=study.ask()
                                t.set_user_attr("request",seq)
                                t.set_user_attr("payload",{"ready":False,"文本":"🪶"})
                                t.set_user_attr("payload",{"ready":True,"文本":"🪶"})
                                param=t.suggest_int("width",0,16)
                                t.report(param+1,0)
                                t.report(param,1)
                                t=study.tell(t,float(param))
                                result=frozen(t)
                                assert result["state"]=="COMPLETE" and result["user"]["payload"]["ready"] and result["intermediate"]=={0:float(param+1),1:float(param)}
                                expected[t._trial_id]=result
                            else:
                                rows=s.get_all_trials(study._study_id,states=(TrialState.COMPLETE,))
                                seed_map={t._trial_id:frozen(t) for t in rows if t._trial_id in seed_ids}
                                assert len(seed_map)==128 and all(expected[k]==v for k,v in seed_map.items())
                            lat.append(time.perf_counter()-start)
                            record(dict(event="ack",seq=seq))
                        except Exception as exc:
                            errors.append(repr(exc));record(dict(event="error",seq=seq,error=repr(exc)))
                            return
                seed_ids={t._trial_id for t in seeds}
                with concurrent.futures.ThreadPoolExecutor(width) as pool:
                    workers=[pool.submit(worker) for _ in range(width)]
                    start=time.monotonic();end[0]=start+5;barrier.wait()
                    for w in workers:w.result()
                sec=time.monotonic()-start;lat.sort()
                rps=len(lat)/sec
                stalled=stalled+1 if width>=16 and rps<=best*1.05 else 0
                best=max(best,rps)
                row=dict(profile=profile,clients=width,ack=len(lat),errors=len(errors),first_error=errors[:1],seconds=sec,ops_s=rps,p95_ms=1000*lat[math.ceil(.95*len(lat))-1] if lat else None)
                phases.append(row)
                (out/"phases.json").write_text(json.dumps(phases,indent=2))
                print(json.dumps(row),flush=True);os.fsync(f.fileno())
                if errors or stalled>=2:break
    s.remove_session();s.engine.dispose()
    fresh=storage(name)
    all_rows={x._trial_id:frozen(x) for x in fresh.get_all_trials(study._study_id)}
    assert all(all_rows[k]==v for k,v in expected.items())
    (out/"cold.json").write_text(json.dumps(dict(verified=len(expected),extra={k:v for k,v in all_rows.items() if k not in expected}),ensure_ascii=False))
    (out/"full-trials.json").write_text(json.dumps(all_rows,ensure_ascii=False))
    fresh.remove_session();fresh.engine.dispose()
if __name__=="__main__":
    test(sys.argv[1])
