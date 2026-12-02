// Generate the prompt tag catalog schema for the SQL repository's standalone deployment.
// The repository receives its generated client through PrismaPromptTagRepository.create().
import { readFileSync, writeFileSync } from 'node:fs';
const [dialect,output]=process.argv.slice(2);
if (!['postgresql','mysql'].includes(dialect)||!output) throw new Error('Expected postgresql or mysql and an output file');
const source=readFileSync(new URL('./schema.prisma',import.meta.url),'utf8');
const tag=source.match(/^model PromptTag \{[\s\S]*?^\}/m)?.[0];
if(!tag) throw new Error('Missing PromptTag');
const rows=tag.split('\n').filter(line=>!/^\s+(organization|assignments|createdBy|updatedBy)\s/.test(line));
const model=rows.join('\n').replace('@default(nanoid())',''); // The repository generates every tag id.
const header=`generator client {
  provider = "prisma-client-js"
  output = "./node_modules/.prisma/client"
}
datasource db {
  provider = "${dialect}"
  url = env("DATABASE_URL")
}
`;
writeFileSync(output,header+model+'\n');
