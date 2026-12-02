from prompt_prisma import replay

REFERENCE_BACKEND = "postgres"

async def exercise(url, out, kind):
    """Pezzo publishes and republishes prompt versions via PromptEnvironmentsService. A fresh PrismaService verifies independent dev and production deployments against PostgreSQL."""
    return replay("pezzo",url,out,kind)
