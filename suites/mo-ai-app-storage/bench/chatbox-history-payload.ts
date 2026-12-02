import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { openImageHistory } from './src/renderer/storage/image-history.node'

const fields = ['prompt','referenceImages','generatedImages','generatedImageThumbnails','parentIds','error','errorCode','source']
const arrays = new Set(['referenceImages','generatedImages','generatedImageThumbnails','parentIds'])
function value(field: string, text: string) {
  if (arrays.has(field)) return [text]
  if (field === 'source') return {type:'chatbox_cli', sessionId:text, toolCallId:'t'}
  return text
}
function stored(v: unknown) { return typeof v === 'string' ? v : JSON.stringify(v) }
async function main() {
  const [target,phase,variant,fixtures,receipt] = process.argv.slice(2)
  const repo = openImageHistory(new URL(target))
  await repo.initialize()
  const results: Record<string,string> = {}
  const legacy = variant === 'legacy' || variant === 'inherited'
  for (const field of fields) for (const size of [65535,65536,1048576]) {
    const id=field+'-'+size
    const material=readFileSync(join(fixtures,String(size)),'utf8')
    const overhead=Buffer.byteLength(stored(value(field,'')))
    const body=overhead?material.slice(0,-overhead):material
    const datum=value(field,body)
    assert.equal(Buffer.byteLength(stored(datum)),size)
    const rec={id,createdAt:size,prompt:'sample',referenceImages:['ref'],generatedImages:['image'],status:'done',
      model:{provider:'offline',modelId:'fixture'},parentIds:[],[field]:datum}
    if (phase==='write') {
      if (legacy && size>65535) {
        await assert.rejects(repo.create(rec as any), /larger than Dest length 65535/)
      } else {
        await repo.create(rec as any)
      }
    } else {
      const found=await repo.getById(id)
      if (legacy && size>65535) {assert.equal(found,null);continue}
      assert.ok(found)
      assert.deepEqual((found as any)[field],datum)
      results[id]=createHash('sha256').update(stored((found as any)[field])).digest('hex')
    }
  }
  assert.equal(await repo.getTotal(),fields.length*(legacy?1:3))
  writeFileSync(receipt,JSON.stringify(results))
}
main().then(()=>process.exit(0)).catch(error=>{console.error(error);process.exit(1)})
