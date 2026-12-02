from django_scope import exercise_django
REFERENCE_BACKEND="postgres"

async def exercise(url,out,kind):
    """Khoj's process-lock adapter protects search indexing and scheduled jobs from duplicate execution. A fresh Django process checks active locks, timeout cleanup and the selected task's actual execution on PostgreSQL and MatrixOne."""
    return exercise_django("khoj",url,out,kind)
