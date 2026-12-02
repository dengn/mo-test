"""Exercise Label Studio's labeling workflow against its actual configured Django database."""
import json,os,sys
from pathlib import Path

def run():
    import django
    django.setup()
    from django.core.management import call_command
    from django.db import connection
    from users.models import User
    from projects.models import Project
    from organizations.models import Organization
    from tasks.models import Annotation,Task
    from labels_manager.functions import bulk_update_label
    path=Path(os.environ["LABEL_CASE_JSON"])
    if sys.argv[1]=="warm":
        call_command("migrate",interactive=False,verbosity=0)
        user=User.objects.create_user(email="annotator@example.invalid",password=None)
        org=Organization.create_organization(created_by=user,title="本地标注")
        for i in range(2):
            project=Project.objects.create(title=f"label-project-{i}",organization=org,created_by=user,label_config='<View><Text name="q" value="$text"/><Choices name="choice" toName="q"><Choice value="待审"/><Choice value="通过"/></Choices></View>')
            task=Task.objects.create(project=project,data={"text":"样本 "+str(i)})
            regions=[{"id":"region-1","type":"choices","from_name":"choice","to_name":"q","value":{"choices":["待审"]}}]
            Annotation.objects.create(task=task,project=project,completed_by=user,result=regions)
        selected=Project.objects.get(title="label-project-0")
        changed=bulk_update_label(["待审"],["通过"],org,project=selected)
        assert changed==1,changed
    else:
        rows=[]
        for record in Annotation.objects.select_related("task","project").order_by("project__title"):
            rows.append([record.project.title,record.task.data["text"],record.result[0]["value"]["choices"]])
        assert rows==[["label-project-0","样本 0",["通过"]],["label-project-1","样本 1",["待审"]]],rows
        path.write_text(json.dumps(rows,ensure_ascii=False))
    connection.close()
if __name__=="__main__":
    if os.environ.get("LABEL_USE_PYMYSQL")=="1":
        import pymysql
        pymysql.install_as_MySQLdb()
    run()
