import { authOptions } from "@/lib/auth/options";
import prisma from "@/lib/prisma";
import { promptsetStats } from "@/lib/promptset-stats";
import { getServerSession } from "next-auth";
import { redirect } from "next/navigation";
import { NextRequest, NextResponse } from "next/server";

export async function GET(req: NextRequest) {
  try {
    const session = await getServerSession(authOptions);

    if (!session || !session.user) {
      redirect("/login");
    }
    // calculate the total count of traces
    const projectId = req.nextUrl.searchParams.get("id") as string;
    if (!projectId) {
      return NextResponse.json(
        {
          message: "No project id provided",
        },
        { status: 404 }
      );
    }

    // get the promptsets for the project
    const result = await promptsetStats(prisma, projectId);
    return NextResponse.json({
      result,
    });
  } catch (error) {
    return NextResponse.json(JSON.stringify({ message: error }), {
      status: 400,
    });
  }
}
