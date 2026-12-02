import importlib.util
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """DeepEval's local evaluation run archive. Store a scored conversation and a traced LLM test, reload every payload and mark its upload identifier."""
    from deepeval.sqlite_store import store
    root=Path(__file__).resolve().parents[1]
    fixture=root/"sources/deepeval/tests/test_core/test_sqlite_store.py"
    spec=importlib.util.spec_from_file_location("deepeval_reference_cases",fixture)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    uri=make_url(url)
    target=uri.database if kind=="sqlite" else uri.set(drivername="matrixone").render_as_string(hide_password=False)
    names=["评估 0","评估 1"]
    reports=[]
    for name in names:
        run=module._make_test_run(identifier=name)
        expected=store._to_plain_json(run)
        num=store.write_test_run(run,target,include_row_json=True)
        store.set_confident_test_run_id(target,num,"sync-"+name)
        index,data=store.load_test_run_payload(target,num)
        assert index==num and data==expected
        reports.append([data["identifier"],len(data["testCases"]),len(data["conversationalTestCases"]),data["testPassed"]])
    listed=store.list_test_runs(target)
    assert [r["identifier"] for r in listed]==names[::-1]
    assert [r["confident_test_run_id"] for r in listed]==["sync-"+name for name in reversed(names)]
    assert store.latest_run_id(target)==listed[0]["id"]
    return reports
