import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const source = new URL("./schema.prisma", import.meta.url);
const target = process.argv[2] || fileURLToPath(new URL("./schema.matrixone.prisma", import.meta.url));
let schema = readFileSync(source, "utf8").replace(/provider\s*=\s*"postgresql"/, 'provider = "mysql"');
schema = schema.replace('env("DATABASE_URL")', 'env("PEZZO_MATRIXONE_URL")');
writeFileSync(target, schema);
