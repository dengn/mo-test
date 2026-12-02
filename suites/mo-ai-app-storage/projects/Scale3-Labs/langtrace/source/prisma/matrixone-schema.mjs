import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const source = new URL("./schema.prisma", import.meta.url);
const target = process.argv[2] || fileURLToPath(new URL("./schema.matrixone.prisma", import.meta.url));
let schema = readFileSync(source, "utf8").replace(/provider\s*=\s*"postgresql"/, 'provider = "mysql"');
schema = schema.replace(/env\("POSTGRES_PRISMA_URL"\)/g, 'env("LANGTRACE_MATRIXONE_URL")')
  .replace(/env\("POSTGRES_URL_NON_POOLING"\)/g, 'env("LANGTRACE_MATRIXONE_URL")')
  .replace(/String\[\]\s+@default\(\[\]\)/g, 'Json @default("[]")');
const promptTextFields = {
  Prompt: new Set(["value", "note"]),
  Promptset: new Set(["name", "description"]),
};
schema = schema.replace(/^model (Prompt|Promptset) \{[\s\S]*?^\}/gm, (model, name) =>
  model.replace(/^(\s*)(\w+)([ \t]+String\??)[ \t]*$/gm, (line, indent, field, type) =>
    promptTextFields[name].has(field) ? `${indent}${field}${type} @db.LongText` : line
  )
);
writeFileSync(target, schema);
