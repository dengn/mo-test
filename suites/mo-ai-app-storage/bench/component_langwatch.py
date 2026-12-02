from prompt_prisma import replay
REFERENCE_BACKEND="postgres"

async def exercise(url,out,kind):
    """LangWatch's PrismaPromptTagRepository seeds per-organization prompt tags idempotently, renames a stable tag and deletes with organization scoping, checked from fresh PostgreSQL and MatrixOne clients."""
    return replay("langwatch",url,out,kind)
