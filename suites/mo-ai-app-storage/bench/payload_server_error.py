"""Correlate a client connection reset with the native server log during an exclusive payload measurement."""
from datetime import datetime
import json
from pathlib import Path


def packet_error(folder, receipt, measured):
    client_error=str(receipt.get("exception_chain",receipt.get("error",""))).lower()
    if receipt.get("write_ack") or not any(token in client_error for token in
        ("2013","max_allowed_packet","econnreset","connection reset","server has gone away","lost connection","socket hang up")):
        return None
    root = folder.parent.parent
    meta = json.loads((folder.parent / "main-version.json").read_text())
    path = Path(meta["data_directory"]) / "server.log"
    start = datetime.fromisoformat(measured["before_write"]["at"])
    end = datetime.fromisoformat(measured["at_error"]["at"])
    matches = []
    with path.open("rb") as log:
        for line in log:
            if b"packet bigger than" not in line or b"max_allowed_packet" not in line:
                continue
            entry = json.loads(line)
            when = datetime.strptime(entry["time"], "%Y/%m/%d %H:%M:%S.%f %z")
            if start <= when <= end and entry.get("level") == "ERROR":
                matches.append(entry)
    if len(matches) != 1:
        return None
    proof = dict(build=meta["commit"], binary_sha256=meta["binary_sha256"], server_log=str(path.relative_to(root)),
                 window_start=start.isoformat(), window_end=end.isoformat(), entry=matches[0],
                 source="unique matching native server error within the application's measured write window")
    from component_trial import dump
    dump(folder / "server-packet-error.json", proof)
    return {"message":matches[0]["msg"],"evidence":"server-packet-error.json"}


if __name__=="__main__":
    import sys
    from component_trial import dump
    from payload_queue import boundary_for
    folder=Path(sys.argv[1]).resolve()
    payload=folder/"payload.json"
    receipt=json.loads(payload.read_text())
    measured=json.loads((folder/"payload-resources.json").read_text())
    result=packet_error(folder,receipt,measured)
    assert result
    receipt["native_server_error"]=result
    dump(payload,receipt)
    boundary=folder.parent/(sys.argv[2])/"boundary.json"
    info=json.loads(boundary.read_text())
    assert info["project"]==receipt["project"] and info["last_tested_bytes"]==receipt["bytes"]
    info.update(boundary=boundary_for(receipt),native_server_evidence=folder.name+"/"+result["evidence"])
    dump(boundary,info)
