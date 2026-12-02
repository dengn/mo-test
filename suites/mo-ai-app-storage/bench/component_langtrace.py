from prompt_prisma import replay

REFERENCE_BACKEND = "postgres"

async def exercise(url, out, kind):
    """Langtrace computes per-project promptset statistics through the service used by its authenticated route. Counts, project isolation and stored tags are compared after reconnect with PostgreSQL."""
    return replay("langtrace",url,out,kind)
