const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const [kit, phase] = process.argv.slice(2);
const { PrismaClient } = require(join(kit, "node_modules/@prisma/client"));
const { promptsetStats } = require(join(kit, "promptset-stats.ts"));
const db = new PrismaClient();
const target = { where: { id: "target" } };
const fields = { name: db.promptset, description: db.promptset, value: db.prompt, note: db.prompt };

function fingerprint(text) {
  return { bytes: Buffer.byteLength(text), sha256: createHash("sha256").update(text).digest("hex") };
}

async function run() {
  if (phase === "seed") {
    for (const id of ["target", "sentinel"]) {
      await db.project.create({data: {id, name: id}});
      await db.promptset.create({data: {id, projectId: id, name: "short"}});
      await db.prompt.create({data: {id, promptsetId: id, value: "short", variables: ["q"], tags: ["local"]}});
    }
    return { seeded: 2 };
  }
  if (phase === "write") {
    const data = readFileSync(0, "utf8");
    const results = {};
    for (const [field, model] of Object.entries(fields)) {
      try {
        await model.update({...target, data: { [field]: data }, select: { id: true }});
        results[field] = { accepted: true };
      } catch (error) {
        if (error.code !== "P2000") throw error;
        results[field] = { accepted: false, code: error.code };
      }
    }
    return results;
  }
  assert.equal(phase, "read");
  const sentinel = await promptsetStats(db, "sentinel");
  assert.equal(sentinel[0].totalPrompts, 1);
  assert.equal(sentinel[0].promptset.name, "short");
  assert.equal(sentinel[0].promptset.description, null);
  const original = await db.prompt.findFirst({where:{id:"sentinel"}});
  assert.equal(original.value, "short");
  assert.equal(original.note, null);
  const rows = await promptsetStats(db, "target");
  assert.equal(rows.length, 1);
  assert.equal(rows[0].totalPrompts, 1);
  const prompt = await db.prompt.findFirst(target);
  assert.deepEqual(prompt.tags, ["local"]);
  assert.deepEqual(prompt.variables, ["q"]);
  const values = { name: rows[0].promptset.name, description: rows[0].promptset.description,
                   value: prompt.value, note: prompt.note };
  return Object.fromEntries(Object.entries(values).map(([name, text]) => [name, fingerprint(text)]));
}
run().then(result => console.log(JSON.stringify(result))).catch(error => {
  console.error(String(error).slice(0, 1200)); process.exitCode = 1;
}).finally(() => db.$disconnect());
