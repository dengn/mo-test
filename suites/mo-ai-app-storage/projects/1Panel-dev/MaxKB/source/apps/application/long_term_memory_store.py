"""Persistence used by long-term memory extraction and memory cleanup."""
from application.models import ApplicationLongTermMemory

def find_memory(application_id, chat_user_id):
    return ApplicationLongTermMemory.objects.filter(application_id=application_id, chat_user_id=chat_user_id).first()

def save_extracted_memory(application_id, chat_user_id, content):
    record, _ = ApplicationLongTermMemory.objects.update_or_create(
        application_id=application_id, chat_user_id=chat_user_id, defaults={"memory":content}
    )
    return record

def clear_user_memory(application_id, chat_user_id):
    return ApplicationLongTermMemory.objects.filter(application_id=application_id, chat_user_id=chat_user_id).delete()
