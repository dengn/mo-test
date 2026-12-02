import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';
import {PluginLogStore} from '../sources/deplao/src/services/plugins/PluginStorage';
import {setApiDbProvider} from '../sources/deplao/src/services/api/dbSchema';

const [phase, database, receipt] = process.argv.slice(2);
if (!process.env.DEPLAO_PLUGIN_LOG_MATRIXONE_URL) {
    const db = new DatabaseSync(database);
    setApiDbProvider(() => ({
        exec: s => db.exec(s),
        run: (s,p=[]) => { db.prepare(s).run(...p); },
        runChanges: (s,p=[]) => Number(db.prepare(s).run(...p).changes),
        runInsert: (s,p=[]) => Number(db.prepare(s).run(...p).lastInsertRowid),
        query: (s,p=[]) => db.prepare(s).all(...p) as any,
        queryOne: (s,p=[]) => db.prepare(s).get(...p) as any,
        transaction: fn => {db.exec('BEGIN');try {const v=fn();db.exec('COMMIT');return v;} catch(e){db.exec('ROLLBACK');throw e;}},
        getDbPath: () => database,
    }));
}
const events:string[] = [];
const log = new PluginLogStore((id,_level,msg) => events.push(id+':'+msg));
if (phase === 'payload-write') {
    log.append('field-test','info',readFileSync(0,'utf8'));
    log.flush();
} else if (phase === 'payload-read') {
    const rows=log.list('field-test',1);
    assert.equal(rows.length,1);
    const value=rows[0].message;
    writeFileSync(receipt,JSON.stringify({utf8_bytes:Buffer.byteLength(value),utf16_units:value.length,
        sha256:createHash('sha256').update(value).digest('hex')}));
} else if (phase === 'warm') {
    for(let i=0;i<5010;i++) log.append('summarizer','info','处理 '+i);
    log.append('retriever','warn','索引 🪶');
    log.append('remove','debug','temp');
    log.flush();
    log.prune();
    log.clear('remove');
    assert.equal(events.length,5012);
    assert.deepEqual(log.list('summarizer',2).map(r=>r.message),['处理 5009','处理 5008']);
} else {
    const logs = log.list('summarizer',3);
    const rival = log.list('retriever');
    assert.equal(rival.length,1);
    assert.equal(log.list('remove').length,0);
    assert.ok(logs.every(r=>r.created_at>0));
    assert.deepEqual(logs.map(r=>r.message),['处理 5009','处理 5008','处理 5007']);
    writeFileSync(receipt,JSON.stringify([logs.map(r=>r.message),rival[0].message,rival[0].level]));
}
