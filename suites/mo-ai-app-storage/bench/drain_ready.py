"""Drain ready project pairs at the owning queue's phase boundary using the latest observations."""
import json
import subprocess
import sys
from pathlib import Path
import adaptive_queue as queue
import campaign
from resources import resource_limit

def main():
    root=campaign.R
    campaign.sha=json.loads((campaign.OUT/"main-live-verified.json").read_text())["sha"]
    while (root.parent/"current-batch").resolve()==root and not resource_limit(root) and not (campaign.OUT/"continuing-on-new-main.json").exists():
        if not queue.step():break
        status=subprocess.run([sys.executable,root/"bench/payload_queue.py"],cwd=root)
        status.check_returncode()
        if (campaign.OUT/"continuing-on-new-main.json").exists():break
if __name__=="__main__":main()
