"""Django application workers use fresh connections for contract checks."""
import datetime
import os
import sys
from pathlib import Path
from payload_fixture import for_record

def setup(project,root,name,out):
    if project=="labelstudio":
        repo=root/"sources/label-studio";sys.path.insert(0,str(repo/"label_studio"))
        os.environ.update(DJANGO_SETTINGS_MODULE="core.settings.label_studio",DJANGO_DB="mysql",LATEST_VERSION_CHECK="false",MYSQL_USER="root",MYSQL_PASSWORD="111",MYSQL_HOST="127.0.0.1",MYSQL_PORT="16001",MYSQL_NAME=name,BASE_DATA_DIR=str(out/"label"),COLLECT_ANALYTICS="false",LABEL_STUDIO_SENTRY_DSN="",LABEL_STUDIO_FRONTEND_SENTRY_DSN="",LABEL_STUDIO_COPY_STATIC_DATA="false")
        import pymysql
        pymysql.install_as_MySQLdb()
        import django
        django.setup()
        from django.core.management import call_command
        from users.models import User
        from organizations.models import Organization
        from projects.models import Project
        from tasks.models import Annotation,Task
        call_command("migrate",interactive=False,verbosity=0)
        user=User.objects.create_user(email="annotator@example.invalid",password=None)
        org=Organization.create_organization(created_by=user,title="本地标注")
        pr=Project.objects.create(title="choices",organization=org,created_by=user,label_config='<View><Text name="q" value="$text"/><Choices name="choice" toName="q"><Choice value="reviewed"/></Choices></View>')
        ids={}
        def create(i):
            t=Task.objects.create(project=pr,data={"text":for_record("样本"+str(i),i)})
            a=Annotation.objects.create(project=pr,task=t,completed_by=user,result=[{"id":"r","type":"choices","from_name":"choice","to_name":"q","value":{"choices":["reviewed"]}}]);ids[i]=a.pk
        def check(i):
            a=Annotation.objects.select_related("task").get(pk=ids[i]);assert a.task.data=={"text":for_record("样本"+str(i),i)} and a.result[0]["value"]=={"choices":["reviewed"]}
            return a.task.data["text"]
    else:
        sys.path.insert(0,str(root/"sources/cvat"))
        from cvat_case import OrganizationTestConfig
        from cvat.settings.matrixone import database_config
        from django.conf import settings
        db=database_config("matrixone://root:111@127.0.0.1:16001/"+name)
        settings.configure(DATABASES={"default":db},SECRET_KEY="local",USE_TZ=True,SITE_ID=1,ORG_INVITATION_EXPIRY_DAYS=7,INSTALLED_APPS=["django.contrib.auth","django.contrib.contenttypes","django.contrib.sites","allauth","allauth.account","cvat_case.OrganizationTestConfig"],MIDDLEWARE=["allauth.account.middleware.AccountMiddleware"],DEFAULT_AUTO_FIELD="django.db.models.AutoField")
        import django
        django.setup()
        from django.contrib.auth.models import User,Group,Permission
        from django.contrib.contenttypes.models import ContentType
        from django.db import connection
        from cvat.apps.organizations.models import Invitation,Organization,Membership
        with connection.schema_editor() as ed:
            for model in (ContentType,Permission,Group,User,Organization,Membership,Invitation):ed.create_model(model)
        owner=User.objects.create(username="owner")
        org=Organization.objects.create(slug="labelers",name="标注",owner=owner,contact={})
        stamp=datetime.datetime(2026,12,1,tzinfo=datetime.timezone.utc)
        def create(i):
            user=User.objects.create(username="labeler-"+str(i))
            m=Membership.objects.create(user=user,organization=org,role=Membership.WORKER)
            inv=Invitation.objects.create(key="invite-"+str(i),owner=owner,membership=m);inv.accept(date=stamp)
        def check(i):
            inv=Invitation.objects.select_related("membership__user","membership__organization").get(key="invite-"+str(i))
            assert inv.accepted and inv.membership.user.username=="labeler-"+str(i) and inv.membership.joined_date==stamp and inv.organization_slug=="labelers"
    from django.db import connections
    def closed(fn):
        def call(i):
            try:return fn(i)
            finally:connections.close_all()
        return call
    connections.close_all()
    return closed(create),closed(check),connections.close_all
