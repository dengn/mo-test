// Generate Prisma's MatrixOne data model from the same application schema used by SQLite.
import fs from "node:fs";
import { fileURLToPath } from "node:url";

const schema = fs.readFileSync(fileURLToPath(new URL("./schema.prisma", import.meta.url)), "utf8");
let model = "";
const adapted = schema.split("\n").map(line => {
  if (line.trim() === 'provider = "sqlite"') return '  provider = "mysql"';
  if (line.includes('env("SQLITE_DATABASE_URL")')) return line.replace("SQLITE_DATABASE_URL","OPENLIT_MATRIXONE_URL");
  const matched=/^model (\w+) \{/.exec(line);
  if (matched) model=matched[1];
  if (line === "}") model="";
  if (model === "RealtimeRule" && /^\s*(description|definition)\s+String\s/.test(line))
    return line + " @db.LongText";
  return line;
}).join("\n");
fs.writeFileSync(process.argv[2],adapted);
