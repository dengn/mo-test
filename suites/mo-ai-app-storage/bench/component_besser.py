import importlib
import sys
import types
from pathlib import Path
from sqlalchemy.engine import make_url

def durable_modules():
    root = Path(__file__).resolve().parents[1] / "sources/besser"
    sys.path.insert(0, str(root))
    prefix = "besser.utilities.web_modeling_editor.backend.services"
    # The package initializers also import the optional diagram exporters and LLM runner.
    # Load the actual event manager, settings, cleanup and SSE modules from their source paths.
    for name in (prefix, prefix+".spec_driven"):
        if name not in sys.modules:
            package = types.ModuleType(name)
            package.__path__ = [str(root.joinpath(*name.split(".")))]
            sys.modules[name] = package
    return (importlib.import_module(prefix+".spec_driven."+name) for name in ("run_manager","sse_events"))

async def exercise(url, out, kind):
    """BESSER durable generation manager streams sequenced SSE, resumes past a cursor, and recovers an interrupted run on reopen. Its persisted events are compared with SQLite."""
    manager, events = durable_modules()
    uri = make_url(url)
    path = uri.database if kind=="sqlite" else uri.set(drivername="matrixone").render_as_string(hide_password=False)
    def opened():
        return manager.DurableRunManager(manager.open_run_store(path,has_checkpoint=lambda run:run=="pending"))
    first = opened()
    async def source():
        yield events.format_sse(events.PhaseEvent(phase="generate",message="生成图"))
        yield events.format_sse(events.TextDeltaEvent(delta="数据模型"))
        yield events.format_sse(events.DoneEvent(runId="complete",downloadUrl="/local/data",fileName="model",isZip=False))
    await first.start("complete",source())
    await first.wait("complete")
    assert first.get_run("complete").status=="succeeded"
    first.store.begin_run("pending")
    first.store.append("pending",events.format_sse(events.TextDeltaEvent(delta="已记录")))
    first.store.close()
    second = opened()
    try:
        replay = [manager._parse_frame(frame) async for frame in second.subscribe("complete",after_sequence=1)]
        assert [(kind,v["sequence"]) for kind,v in replay]==[("text",2),("done",3)]
        assert replay[0][1]["delta"]=="数据模型"
        interrupted = second.get_run("pending")
        assert interrupted.status=="interrupted" and interrupted.resume_available
        items=second.store.events_after("pending",0)
        assert [(item.event_type,item.sequence) for item in items]==[("text",1),("error",2)]
        return {"replay":[[kind,v] for kind,v in replay],"interrupted":[[item.event_type,item.sequence,item.payload] for item in items]}
    finally:
        second.store.close()
