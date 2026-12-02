import json
import os
import sys
from pathlib import Path
from uuid import UUID

from bisheng.chat_session.domain.models.project import ChatProject, ChatProjectMembership
from bisheng.chat_session.domain.repositories.project_repository import ProjectRepository
from bisheng.chat_session.domain.schemas.projects import CreateProject, DeleteProject, ProjectActor, RenameProject
from bisheng.common.errcode.chat import ProjectUnavailableError
from bisheng.core.context.manager import app_context
from bisheng.core.database.manager import DatabaseManager, sync_get_database_connection

app_context.register_context(DatabaseManager(os.environ["BISHENG_CASE_URL"]), lazy=True)
connection = sync_get_database_connection()
actor = ProjectActor(1, 11)
other = ProjectActor(2, 11)
project, deleted = UUID(int=37), UUID(int=38)
repository = ProjectRepository()
if sys.argv[1] == "warm":
    for model in (ChatProject, ChatProjectMembership):
        model.__table__.create(connection.engine)
    for ident in (project, project, deleted):
        response = repository.execute(actor, CreateProject(operation="create", project_id=ident, name="研讨"))
        assert response["outcome"]["project_id"] == str(ident)
    repository.execute(actor, RenameProject(operation="rename", project_id=project, name="知识库一"))
    repository.execute(actor, DeleteProject(operation="delete", project_id=deleted))
else:
    def read(owner, ident):
        return repository.transaction(owner, lambda db: repository.project(db, owner, ident).name)
    assert read(actor, project) == "知识库一"
    denied = []
    for who, ident in ((other, project), (actor, deleted)):
        try:
            read(who, ident)
        except ProjectUnavailableError:
            denied.append(str(ident))
    assert len(denied) == 2
    Path(os.environ["BISHENG_RECEIPT"]).write_text(json.dumps({"name":read(actor,project),"unavailable":denied}))
connection.close_sync()
