import type { PrismaClient } from "@prisma/client";

export async function promptsetStats(prisma: PrismaClient, projectId: string) {
  const promptsets = await prisma.promptset.findMany({
    where: {
      projectId,
    },
    orderBy: {
      createdAt: "desc",
    },
  });

  const result: any[] = [];
  for (const promptset of promptsets) {
    const totalPrompts = await prisma.prompt.count({
      where: {
        promptsetId: promptset.id,
      },
    });
    result.push({
      promptset,
      totalPrompts,
    });
  }
  return result;
}
