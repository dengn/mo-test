import asyncio,importlib,json,os,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
project=sys.argv[1]
case=importlib.import_module('component_'+project)
backend=getattr(case,'REFERENCE_BACKEND','sqlite')
out=root/'results'/(backend+'-reference-'+project+'-'+sys.argv[2])
out.mkdir()
url="sqlite+aiosqlite:///"+str(out/'oracle.sqlite')
case=importlib.import_module('component_'+project)
result=asyncio.run(case.exercise(url,out,backend))
(out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str))
