import contextlib,json,os,subprocess,sys
from pathlib import Path
from sqlalchemy.engine import make_url
from neo4j_reference import reference
REFERENCE_BACKEND="neo4j"

async def exercise(url,out,kind):
    """Neo4j LLM Graph Builder's QA chat history returns a seven-message window, normalizes email identity, preserves order and clears one user's conversation. Independent warm and cold processes compare native MatrixOne with a local Neo4j Community server."""
    root=Path(__file__).resolve().parents[1]
    receipt=out/(kind+"-history.json")
    with contextlib.ExitStack() as stack:
        env=dict(os.environ,GRAPH_RECEIPT=str(receipt))
        if kind=="neo4j":env["BENCH_NEO4J"]=stack.enter_context(reference(out))
        else:env["GRAPH_BUILDER_MATRIXONE_HISTORY_URL"]=make_url(url).set(drivername="mysql+pymysql").render_as_string(hide_password=False)
        for phase in ("warm","cold"):
            subprocess.run([sys.executable,root/"bench/llmgraphbuilder_case.py",phase],env=env,cwd=root,check=True,timeout=95)
    return json.loads(receipt.read_text())
