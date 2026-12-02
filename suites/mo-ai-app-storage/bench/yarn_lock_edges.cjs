const fs = require('node:fs');
const [parser, projectPath, solvedPath, outputPath, spec] = process.argv.slice(2);
const locks = require(parser);
function parse(file) {
  const document = locks.parse(fs.readFileSync(file, 'utf8'));
  if (document.type !== 'success') throw Error('Unable to parse Yarn classic lock '+file);
  return document.object;
}
const upstream = parse(projectPath);
const solved = parse(solvedPath);
const added = {};
const visited = new Set();
function visit(selector) {
  if (visited.has(selector)) return;
  visited.add(selector);
  const data = upstream[selector] || solved[selector];
  if (!data || !data.version || !data.integrity) throw Error('Unpinned selector '+selector);
  if (!upstream[selector]) added[selector] = data;
  for (const [name, range] of Object.entries({...data.dependencies,...data.optionalDependencies})) {
    visit(name+'@'+range);
  }
}
visit('mysql2@'+spec);
const original = fs.readFileSync(projectPath, 'utf8');
const extension = Object.keys(added).length ? '\n'+locks.stringify(added).split('\n').filter(line=>!line.startsWith('#')).join('\n').trimStart() : '';
fs.writeFileSync(outputPath, original+extension);
const replay = parse(outputPath);
for (const key of Object.keys(upstream)) if(JSON.stringify(upstream[key])!==JSON.stringify(replay[key])) throw Error('changed previous dependency '+key);
console.log(JSON.stringify({visited:[...visited].sort(),added:Object.keys(added).sort(),originalEntries:Object.keys(upstream).length,driverVersion:replay['mysql2@'+spec].version}));
