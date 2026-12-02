import os
import sys
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url, out, kind):
    """Agent-MemoryForge gateway quota store. Record per-tenant token usage, change quotas, verify accept/reject decisions and reopen monthly summaries."""
    project=Path(__file__).resolve().parents[1]/"sources/memoryforge"
    sys.path.insert(0,str(project))
    from agent_runtime.product.usage_store import open_usage_store
    if kind=="matrixone":
        os.environ["AGENT_MEMORY_MATRIXONE_USAGE_URL"]=make_url(url).set(drivername="mysql").render_as_string(hide_password=False)
    else:
        os.environ.pop("AGENT_MEMORY_MATRIXONE_USAGE_URL",None)
    def open_store():
        return open_usage_store(str(out/"usage-reference.sqlite"))
    store=open_store()
    scope=dict(tenant_id="t",workspace_id="w",user_id="u")
    for quota in [12,20]:
        store.set_quota(**scope,monthly_token_quota=quota)
    month="2026-02"
    for tenant,ins,outs in [("t",3,2),("t",4,3),("other",50,5)]:
        store.record_usage(**dict(scope,tenant_id=tenant),agent_id="a",model="local",input_tokens=ins,output_tokens=outs,status="ok",month=month)
    store=open_store()
    allowed=store.check_quota(**scope,month=month,estimated_tokens=8)
    blocked=store.check_quota(**scope,month=month,estimated_tokens=9)
    assert allowed.allowed and blocked.blocked and blocked.used_tokens==12
    assert store.get_month_usage(**scope,month="2026-03")==0
    assert store.get_month_usage(**dict(scope,tenant_id="other"),month=month)==55
    summary=store.list_usage_summary(**scope,month=month)[0]
    assert (summary.request_count,summary.total_tokens,summary.remaining_tokens)==(2,12,8)
    assert store.delete_quotas_for_user(tenant_id="t",user_id="u")==1
    assert open_store().get_quota(**scope) is None
    return {"allowed":allowed.to_dict(),"blocked":blocked.to_dict(),"counts":[summary.request_count,summary.total_tokens,summary.remaining_tokens]}
