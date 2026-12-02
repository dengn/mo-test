import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { writeFileSync } from "node:fs";
import { MongoClient } from "mongodb";
import { UserSettingsStore } from "./userSettingsStore";

function prompt(size: number) {
  const prefix = "离线样本 🪶 ";
  const fill = size - Buffer.byteLength(prefix);
  return prefix + createHash("shake256", {outputLength: Math.ceil(fill / 4) * 3})
    .update("MatrixOne application fixture " + size).digest("base64").slice(0, fill);
}

async function main() {
  const [phase, file] = process.argv.slice(2);
  const mongo = process.env.LOCAL_MONGODB_URL ? await MongoClient.connect(process.env.LOCAL_MONGODB_URL) : undefined;
  const store = new UserSettingsStore(() => mongo!.db().collection("settings"), process.env.CHATUI_MATRIXONE_SETTINGS_URL);
  const viewer = {sessionId: "field-atomicity", userId: {$exists: false as const}};
  const accepted = mongo ? 1 << 20 : 32 << 20;
  const rejected = mongo ? 16 << 20 : 64 << 20;
  if (phase === "write") {
    await store.updateOne(viewer, {$set: {activeModel: "local", customPrompts: {summary: prompt(accepted)}}}, {upsert: true});
    let failure: any;
    try {
      await store.updateOne(viewer, {$set: {activeModel: "oversize", customPrompts: {summary: prompt(rejected)}}});
    } catch (err) {
      failure = err;
    }
    assert.ok(failure, "expected the oversized settings update to fail");
    const serverLimit = mongo ? (await mongo.db().command({hello: 1})).maxBsonObjectSize : undefined;
    writeFileSync(file, JSON.stringify({accepted, rejected, serverMaxBsonBytes: serverLimit,
      name: failure.name, code: failure.code, message: failure.message, stack: String(failure.stack).slice(0, 1500)}));
  } else {
    const saved = await store.findOne(viewer);
    assert.equal(saved?.activeModel, "local");
    const retained = saved?.customPrompts?.summary;
    assert.equal(retained, prompt(accepted));
    await store.updateOne(viewer, {$set: {activeModel: "after-reconnect"}});
    assert.equal((await store.findOne(viewer))?.activeModel, "after-reconnect");
    writeFileSync(file, JSON.stringify({retainedBytes: Buffer.byteLength(retained!),
      retainedSha256: createHash("sha256").update(retained!).digest("hex"), laterWriteVerified: true}));
  }
  await mongo?.close();
}

main().then(() => process.exit(0)).catch(error => {console.error(error); process.exit(1)});
