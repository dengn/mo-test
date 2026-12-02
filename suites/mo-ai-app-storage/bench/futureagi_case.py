import json, os, sys
from pathlib import Path
from django.apps import AppConfig
from django.conf import settings

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"sources/futureagi/futureagi"))
from model_hub.metric_prompt_database import configure_prompt_checks
class MetricModelConfig(AppConfig):
    name="model_hub"
    def import_models(self):
        self.models=self.apps.all_models[self.label]
        from model_hub import metric_prompt_checks
        self.models_module=metric_prompt_checks

def configure():
    native=os.getenv("APP_MATRIXONE_URL")
    db={"default":json.loads(os.environ["APP_REFERENCE_DB"])} if not native else {"default":{"ENGINE":"django.db.backends.sqlite3","NAME":":memory:"}}
    routers=[]
    if native:configure_prompt_checks(db,routers,native)
    settings.configure(DATABASES=db,DATABASE_ROUTERS=routers,INSTALLED_APPS=[MetricModelConfig.__module__+".MetricModelConfig"],SECRET_KEY="fixture",USE_TZ=True)
    import django
    django.setup()

def run(phase):
    configure()
    from django.db import connections
    from model_hub.metric_prompt_checks import PromptChecker,cached_metric_prompt,record_metric_prompt
    if phase=="warm":
        with connections[PromptChecker.objects.db].schema_editor() as editor:editor.create_model(PromptChecker)
        record_metric_prompt("摘要",{"prompts":"忽略未确认","is_ambiguity":True,"explanation":"ambiguous"})
        record_metric_prompt("摘要",{"prompts":"请用一句话概括 🪶","is_ambiguity":False,"explanation":"confirmed"})
        r=record_metric_prompt("旧提示",{"prompts":"retired","is_ambiguity":False})
        r.deleted=True;r.save(update_fields=["deleted"])
        record_metric_prompt("分类",{"prompts":"选择一个分类","is_ambiguity":False})
    else:
        values=[cached_metric_prompt(k) for k in ("摘要","旧提示","分类","missing")]
        assert values==["请用一句话概括 🪶",None,"选择一个分类",None]
        Path(os.environ["APP_RECEIPT"]).write_text(json.dumps(values,ensure_ascii=False))
if __name__=="__main__":run(sys.argv[1])
