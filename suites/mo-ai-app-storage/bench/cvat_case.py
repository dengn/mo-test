import json
import os
import sys
from pathlib import Path
from django.apps import AppConfig

class OrganizationTestConfig(AppConfig):
    name="cvat.apps.organizations"

def run():
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"sources/cvat"))
    from django.conf import settings
    if os.environ.get("CVAT_MATRIXONE_URL"):
        from cvat.settings.matrixone import database_config
        db=database_config(os.environ["CVAT_MATRIXONE_URL"])
    else:db=json.loads(os.environ["CVAT_REFERENCE_DB"])
    settings.configure(DATABASES={"default":db},SECRET_KEY="local-fixture",USE_TZ=True,SITE_ID=1,ORG_INVITATION_EXPIRY_DAYS=7,
                       INSTALLED_APPS=["django.contrib.auth","django.contrib.contenttypes","django.contrib.sites","allauth","allauth.account","__main__.OrganizationTestConfig"],
                       MIDDLEWARE=["allauth.account.middleware.AccountMiddleware"],DEFAULT_AUTO_FIELD="django.db.models.AutoField")
    import django
    django.setup()
    from django.contrib.auth.models import Group,Permission,User
    from django.contrib.contenttypes.models import ContentType
    from django.db import connection
    from cvat.apps.organizations.models import Invitation,Organization,Membership
    from datetime import datetime,timezone
    if sys.argv[1]=="warm":
        with connection.schema_editor() as editor:
            for model in (ContentType,Permission,Group,User,Organization,Membership,Invitation):editor.create_model(model)
        owner=User.objects.create(username="owner")
        labeler=User.objects.create(username="annotator")
        for name in ("team-a","team-b"):
            org=Organization.objects.create(slug=name,name="标注组",owner=owner,contact={"batch":"中文"})
            membership=Membership.objects.create(user=labeler,organization=org,role=Membership.WORKER)
            inv=Invitation.objects.create(key=name,owner=owner,membership=membership)
            if name=="team-a":
                inv.accept(date=datetime(2025,1,2,3,4,tzinfo=timezone.utc))
                inv.accept(date=datetime(2026,1,2,3,4,tzinfo=timezone.utc))
    else:
        result=[]
        for inv in Invitation.objects.select_related("membership__organization","membership__user").order_by("key"):
            m=inv.membership
            result.append([inv.organization_slug,m.user.username,inv.accepted,m.joined_date.isoformat() if m.joined_date else None,m.organization.contact])
        assert result==[["team-a","annotator",True,"2025-01-02T03:04:00+00:00",{"batch":"中文"}],["team-b","annotator",False,None,{"batch":"中文"}]],result
        Path(os.environ["CVAT_RECEIPT"]).write_text(json.dumps(result,ensure_ascii=False))
    connection.close()
if __name__=="__main__":run()
