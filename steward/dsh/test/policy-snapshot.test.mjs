// Scripted model decisions exercise the shipped profile's actual PTC, safety and attachment paths.
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { mkdir, mkdtemp, readdir, readFile, rm, symlink, writeFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { test } from 'node:test'
import { pathToFileURL } from 'node:url'
import { launchProfile } from './profile-test.mjs'

// Valid three-pixel JPEG to exercise the attachment store without an image library.
const jpeg = '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAMBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACP/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AP7//2Q=='

test('PandaOmron Ego profile feeds wait and stop images to S2 between navigation receipts', { timeout: 120000 }, async t => {
  const root = await mkdtemp(join(tmpdir(), 'steward-policy-replay-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  const requests = []
  const control = { policyEnabled: true, owner: 'operator' }
  const job = { job_id: 'policy-1', episode: 3, state: 'running' }
  let receipt, nextId = 1
  const server = createServer(async (req, res) => {
    let raw = ''
    for await (const chunk of req) raw += chunk
    const body = raw && JSON.parse(raw)
    const path = new URL(req.url, 'http://localhost').pathname.replace(/^\/instance\/panda/, '')
    requests.push([path, body])
    if (path === '/ego/predict') receipt = { ...body, id: 'nav-' + nextId++, plan: {}, risk: 0.05, feasible: true }
    const navigation = { id: 'drive', skill: 'navigate', state: 'succeeded', log: [] }
    const response = {
      '/ego/control': control,
      '/ego/body': { policyEnabled: true, instance: 'panda', embodiment: 'robocasa-panda-omron' },
      '/ego/predict': receipt, '/ego/receipt': receipt, '/skill/run': navigation, '/skill/wait': navigation,
      '/ego/policy/list': { default: 'xiaomi' }, '/ego/policy/execute': job, '/ego/policy/wait': job,
      '/ego/policy/view': { jpeg, episode: 3, stamp: 1.5 }, '/ego/policy/stop': { ...job, state: 'stopped' },
    }[path]
    res.writeHead(response ? 200 : 404, { 'content-type': 'application/json' })
    res.end(JSON.stringify(response ?? { error: 'Unexpected request' }))
  })
  server.listen(0, '127.0.0.1')
  t.after(async () => { server.closeAllConnections(); await new Promise(ok => server.close(ok)) })
  await once(server, 'listening')
  const home = join(root, 'home')
  const profile = join(home, 'profiles/ego')
  const bundle = resolve(import.meta.dirname, '../packages/dsh-bundle-ego')
  await mkdir(join(profile, 'node_modules/@steward'), { recursive: true })
  await symlink(bundle, join(profile, 'node_modules/@steward/dsh-bundle-ego'), 'junction')
  await writeFile(join(profile, 'package.json'), JSON.stringify({ name: 'test-ego', private: true,
    dependencies: { '@steward/dsh-bundle-ego': 'link:' + bundle },
    dsh: { profile: { bundles: ['@deepseek-ai/dsh-base', '@deepseek-ai/dsh-headless', '@steward/dsh-bundle-ego'] } } }))
  await writeFile(join(profile, 'cordis.yml'), '[]\n')
  const patch = join(root, 'patch.json')
  await writeFile(patch, JSON.stringify([
    { id: 'session-title-llm', disabled: true },
    { id: 'session-persistence-jsonl', config: { root: './sessions', compression: 'none' } },
    { id: 'steward-ego-runtime', config: { endpoint: 'http://127.0.0.1:' + server.address().port, owner: 'operator' } },
    { id: 'llm-deepseek', disabled: true }, { id: 'llm-deepseek-account', disabled: true },
    { insert: [{ id: 'llm-replay', name: pathToFileURL(createRequire(import.meta.url).resolve('@deepseek-ai/dsh-llm-replay')).href,
      config: { providers: [{ id: 'deepseek-official', models: [{ id: 'deepseek-flash', contextWindow: 128000,
        reasoningEfforts: ['low'], inputModalities: ['text', 'image'] }] }] } }] },
  ]))
  const env = { ...process.env, DSH_HOME: home, DSH_SNAPSHOT_FILE: join(import.meta.dirname, 'snapshots/policy/session.v4.jsonl') }
  delete env.DEEPSEEK_API_KEY
  delete env.DEEPSEEK_BASE_URL
  const output = await launchProfile(['--profile', 'ego', '--patch', patch, '--json', 'Open both cabinet doors and return.'], root, env)
  const events = output.trim().split('\n').filter(line => line.startsWith('{')).map(JSON.parse)
  const results = events.filter(e => e.type === 'tool_result')
  assert.deepEqual(results.map(e => e.status), ['completed', 'completed', 'completed'], output)
  assert.deepEqual(requests.map(([path]) => path), [
    '/ego/control', '/ego/body', '/ego/predict', '/ego/receipt', '/skill/run', '/skill/wait',
    '/ego/policy/list', '/ego/control', '/ego/policy/execute', '/ego/policy/wait', '/ego/policy/view',
    '/ego/policy/stop', '/ego/policy/view', '/ego/predict', '/ego/receipt', '/skill/run', '/skill/wait',
  ])
  assert.deepEqual(requests.filter(([path]) => path === '/skill/run').map(([, body]) => body.receipt), ['nav-1', 'nav-2'])
  const logs = await readdir(join(root, 'sessions'), { recursive: true })
  const rawSession = await readFile(join(root, 'sessions', logs.find(p => p.endsWith('session.v4.jsonl'))), 'utf8')
  // PTC defers images as user messages for the next model request, separate from the program's text log.
  const evidence = rawSession.trim().split('\n').map(JSON.parse)
    .filter(row => row.type === 'user/message' && row.data.source.kind === 'ptc-mode')
    .map(row => row.data.content)
  assert.deepEqual(evidence.map(blocks => JSON.parse(blocks[0].text).state), ['running', 'stopped'])
  assert.deepEqual(evidence.map(blocks => blocks[1].attachment.mediaType), ['image/jpeg', 'image/jpeg'])
  assert.ok(!rawSession.includes(jpeg))
})
