import json, os, sys
from pathlib import Path

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"sources/quivr/scripts/eval"))
from search_campaign import open_study, objectives, suggest

spec={"policy":{"baseline":{}},"space":{"candidate_count":{"choices":[20,40,60]}}}
with open_study("retrieval-calibration",os.environ["QUIVR_STUDY_URL"],seed=17) as study:
    if sys.argv[1]=="warm":
        for i,depth in enumerate([20,40,60]):
            study.enqueue_trial({"candidate_count":depth})
            trial=study.ask()
            config=suggest(trial,spec)
            assert config["candidate_count"]==depth
            report={"aggregate_sets":{"synthetic":{"candidate":{"ndcg_at_10":[0.7,0.9,0.8][i],"cost_per_search_usd":[0.01,0.02,0.03][i],"latency_p95_ms":[9,12,16][i]}}}}
            trial.set_user_attr("corpus","本地检索")
            study.tell(trial,objectives(report,{"synthetic":1}))
        study.set_user_attr("confirmations",{"1":{"accepted":True}})
    else:
        trials=[[t.number,t.params["candidate_count"],t.values,t.user_attrs["corpus"]] for t in study.trials]
        pareto=sorted(t.number for t in study.best_trials)
        assert len(trials)==3 and pareto==[0,1] and trials[1]==[1,40,[0.9,0.02,12.0],"本地检索"]
        assert study.user_attrs["confirmations"]=={"1":{"accepted":True}}
        Path(os.environ["APP_RECEIPT"]).write_text(json.dumps([trials,pareto,study.user_attrs]))
