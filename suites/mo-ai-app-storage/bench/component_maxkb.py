from django_scope import exercise_django
REFERENCE_BACKEND="postgres"
async def exercise(url,out,kind):
    """MaxKB's long-term memory extraction store saves and overwrites memory summaries for an application/user pair, clears one user, and reopens the Django ORM to check Unicode text and application isolation against PostgreSQL."""
    return exercise_django("maxkb",url,out,kind)
