import json,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"sources/maxkb/apps"))
os.environ["MAXKB_CONFIG_TYPE"]="ENV"
os.environ["MAXKB_LOG_DIR"]=str(Path(os.environ["APP_RECEIPT"]).parent/"maxkb-logs")
from django.conf import settings
from django.apps import AppConfig
class UsersModelsConfig(AppConfig):
    name="users"
from application.matrixone_memory import configure_memory_database
native=os.getenv("APP_MATRIXONE_URL")
if native:os.environ["MAXKB_MATRIXONE_MEMORY_URL"]=native
db={"default":json.loads(os.environ["APP_REFERENCE_DB"])} if not native else {"default":{"ENGINE":"django.db.backends.sqlite3","NAME":":memory:"}}
settings.configure(DATABASES=db,DATABASE_ROUTERS=configure_memory_database(db,[]),INSTALLED_APPS=["django.contrib.auth","django.contrib.contenttypes",UsersModelsConfig.__module__+".UsersModelsConfig","common","models_provider","knowledge","tools","system_manage","application"],SECRET_KEY="local",USE_TZ=True,DEFAULT_AUTO_FIELD="django.db.models.BigAutoField")
import django
django.setup()
from django.db import connections
from application.models import ApplicationLongTermMemory
from application.long_term_memory_store import find_memory,save_extracted_memory,clear_user_memory
a="00000000-0000-4000-8000-000000000001";b="00000000-0000-4000-8000-000000000002"
def run(phase):
    if phase=="warm":
        with connections[ApplicationLongTermMemory.objects.db].schema_editor() as editor:editor.create_model(ApplicationLongTermMemory)
        one=save_extracted_memory(a,"u","初稿")
        assert save_extracted_memory(a,"u","偏好中文 🪶").pk==one.pk
        save_extracted_memory(b,"u","其他应用")
        save_extracted_memory(a,"drop","临时")
        clear_user_memory(a,"drop")
    else:
        result=[find_memory(a,"u").memory,find_memory(b,"u").memory,find_memory(a,"drop") is None]
        assert result==["偏好中文 🪶","其他应用",True]
        Path(os.environ["APP_RECEIPT"]).write_text(json.dumps(result,ensure_ascii=False))

if __name__=="__main__":run(sys.argv[1])
