// Replay the same robot tools through the shipped PTC profile across two tasks and a protection review.
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { mkdir, mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { test } from 'node:test'
import { launchProfile } from './profile-test.mjs'

const replayPlugin = pathToFileURL(createRequire(import.meta.url).resolve('@deepseek-ai/dsh-llm-replay')).href
const bodySkills = ['look_around', 'navigate', 'pick', 'place']
const observed = {
  kitchen: { cup: 'e:1', table: 'e:2' },
  guests: { sofa: 'e:8', tray: 'e:9', cookies: 'e:10', soda: 'e:11', book: 'e:12', sideTable: 'e:13' },
}
const s0 = { body_stop: 'control', ego_motion_status: 'read', body_set_lift: 'control',
  body_execute_rab_actions: 'control' }

function modelReply(block) {
  const tool = block.type === 'tool-call'
  return { kind: 'chunks', chunks: [
    { type: 'block-start', index: 0, blockType: block.type },
    { type: 'block-end', index: 0, block },
    { type: 'finish', reason: { kind: tool ? 'tool-calls' : 'stop' } },
  ] }
}

function program(code, id = 'program') {
  return modelReply({ type: 'tool-call', id, name: 'run_code',
    arguments: JSON.stringify({ code, description: 'Robot task fixture' }) })
}

function startFixture(t) {
  const calls = [], receipts = new Map(), jobs = new Map()
  let scene, placements, approached, held, review, loseEvidence
  const server = createServer(async (req, res) => {
    let raw = ''
    for await (const chunk of req) raw += chunk
    const body = raw ? JSON.parse(raw) : undefined
    const { pathname: path, searchParams: query } = new URL(req.url, 'http://localhost')
    calls.push([path, body])
    let value
    if (path === '/ego/control') value = { capabilities: { body: 'agibot-g1', skills: bodySkills,
      configuredSkills: query.has('sessionId') ? [{ skillId: 'move_can', implementationId: 'can_policy', type: 'Policy', available: true, description: 'Move the can', version: 'v1' }] : [],
      cameras: [], arms: [], s0Tools: s0, rabTimingIssue: null, skillStatus: true } }
    if (path === '/ego/summary') value = { objects: Object.entries(observed[scene])
      .filter(([label]) => scene !== 'guests' || approached || label !== 'tray')
      .map(([role, id]) => ({ role, id, on: loseEvidence ? undefined : placements[id] })) }
    if (path === '/ego/explore' && !review) {
      value = { id: 'explore', skill: 'look_around', state: 'succeeded', log: [] }
      jobs.set(value.id, value)
    }
    if (path === '/ego/predict') {
      value = { id: 'r' + receipts.size, ...body, feasible: true, risk: 0, issues: [], expiresAt: 60, plan: {} }
      receipts.set(value.id, value)
    }
    if (path === '/ego/policy/run' && !review && body.taskId === 'policy-parent') {
      value = { jobId: 'pj-1', state: 'running' }
    }
    if (path === '/ego/policy/status') value = { jobId: query.get('job'), state: 'returned' }
    if (path === '/ego/receipt') value = receipts.get(query.get('id'))
    if (path === '/skill/run' && !review) {
      const { skill, params } = receipts.get(body.receipt)
      if (skill === 'navigate') approached = true
      if (skill === 'pick') held = params.target
      if (skill === 'place' && held) {
        placements[held] = params.on
        held = null
      }
      value = { id: 'j' + jobs.size, skill, state: 'succeeded', log: [] }
      jobs.set(value.id, value)
    }
    if (path === '/skill/wait' || path === '/skill/status') value = jobs.get(body?.job ?? query.get('job'))
    res.writeHead(value === undefined ? 404 : 200, { 'content-type': 'application/json' })
    res.end(JSON.stringify(value ?? { error: 'Unexpected robot API call' }))
  })
  server.listen(0, '127.0.0.1')
  t.after(async () => { server.closeAllConnections(); await new Promise(resolve => server.close(resolve)) })
  return {
    async endpoint() {
      await once(server, 'listening')
      return 'http://127.0.0.1:' + server.address().port
    },
    reset(nextScene, options = {}) {
      scene = nextScene
      review = options.review ?? false
      loseEvidence = options.loseEvidence ?? false
      approached = false
      held = null
      placements = {}
      calls.length = 0
      receipts.clear()
      jobs.clear()
    },
    calls,
    placed() { return placements },
  }
}

const moveCode = `
  for (const [skill, input] of [['pick', {target:args.object}], ['place', {on:args.support}]]) {
    const plan = await tools.ego_predict({skill, ...input});
    if (!plan.feasible) throw new Error('not feasible');
    const job = await tools.skill_run({receipt:plan.receipt, wait:false});
    const status = await tools.skill_status({job:job.job});
    if (status.state !== 'succeeded') throw new Error('skill did not finish');
  }
  const state = await tools.ego_state({});
  const seen = state.objects.find(object => object.id === args.object);
  return seen?.on === args.support ? 'confirmed' : 'unknown';
`
const saved = { name: 'move_to_support', layer: 'skill', description: 'Move and verify support',
  requires: 'Object and support observed', ensures: 'Support is verified or result is unknown',
  parameters: { object: 'Current object ID', support: 'Current support ID' }, code: moveCode }
const find = `const find = (state, role) => state.objects.find(object => object.role === role)?.id;`
const compile = `const AsyncFunction = (async () => {}).constructor;`
const stop = modelReply({ type: 'text', text: 'Fixture finished.' })

test('Ego PTC advertises and enforces the task catalogue, and saved programs work with new observations', { timeout: 120000 }, async t => {
  const root = await mkdtemp(join(tmpdir(), 'steward-tool-catalogue-'))
  t.after(() => rm(root, { recursive: true, force: true }))
  const fixture = startFixture(t)
  const endpoint = await fixture.endpoint()
  const env = { ...process.env, DSH_HOME: join(root, 'home'), STEWARD_CONSOLE_SESSION_TOOLS: '1' }
  delete env.DEEPSEEK_API_KEY
  delete env.DEEPSEEK_BASE_URL
  const launch = (args, extra) => launchProfile(args, root, { ...env, ...extra })
  await launch(['--profile', 'ego', '--from-default-profile', 'headless', '--dump-default-config'])
  await launch(['plugin', '--profile', 'ego', 'add', join(import.meta.dirname, '../packages/dsh-bundle-ego')])
  async function run(id, prompt, replies, { readOnly = false, reportTools = true, skillSessionId } = {}) {
    const fixturePath = join(root, id + '.json')
    const sessions = join(root, id)
    await mkdir(sessions)
    await writeFile(fixturePath, JSON.stringify([...replies, stop]))
    const patch = [
      { id: 'steward-ego-runtime', config: { endpoint, readOnly, ...(skillSessionId ? { skillSessionId, taskId: 'policy-parent', owner: 'operator' } : {}) } },
      { id: 'session-title-llm', disabled: true },
      { id: 'session-persistence-jsonl', config: { root: sessions, compression: 'none' } },
      { id: 'session-log-deepseek', config: { enabled: false } },
      { id: 'agent-default-model', config: { provider: 'deepseek-official', model: 'deepseek-flash' } },
      { id: 'llm-deepseek', disabled: true }, { id: 'llm-deepseek-account', disabled: true },
      { insert: [{ id: 'llm-replay', name: replayPlugin, config: { file: fixturePath, overrideFile: fixturePath,
        providers: [{ id: 'deepseek-official', models: [{ id: 'deepseek-flash', contextWindow: 128000,
          reasoningEfforts: ['low'] }] }] } }] },
    ]
    const patchPath = join(root, id + '.patch.json')
    await writeFile(patchPath, JSON.stringify(patch))
    const output = await launch(['--profile', 'ego', '--patch', patchPath, '--json', prompt], {
      STEWARD_CONSOLE_TURN_ID: id, STEWARD_CONSOLE_SESSION_TOOLS: reportTools ? '1' : '0',
    })
    const events = output.trim().split('\n').filter(line => line.startsWith('{')).map(line => JSON.parse(line))
    const catalogues = events.filter(event => event.type === 'steward_tool_catalog')
    assert.equal(catalogues.length, reportTools ? 1 : 0, output)
    const [catalogue] = catalogues
    const files = await readdir(sessions, { recursive: true })
    const log = files.find(path => path.endsWith('session.v4.jsonl'))
    assert.ok(log, 'the actual request and nested calls must be persisted')
    const rows = (await readFile(join(sessions, log), 'utf8')).trim().split('\n').map(line => JSON.parse(line))
    assert.deepEqual(rows.find(row => row.type === 'request/header').data.header.tools.map(tool => tool.name), ['run_code'])
    const system = JSON.stringify(rows.find(row => row.type === 'system/message').data).replaceAll('\\n', '\n')
    assert.match(system, /\bego_predict: \{/)
    assert.match(system, /\bego_state: (\{|Record)/)
    assert.match(system, /skill:[^\n]*pick[^\n]*place/)
    if (catalogue) {
      assert.equal(catalogue.turnId, id)
      assert.equal(catalogue.invocation, 'ptc')
      assert.deepEqual(catalogue.predictSkills, ['navigate', 'pick', 'place'])
      assert.equal(catalogue.groups.ego_predict, 'skill')
      assert.equal(catalogue.groups.ego_state, 'perception')
      assert.ok(!catalogue.tools.some(name => /^(world_|bash$|pwsh$|fs$|fs_search$)/.test(name)))
    }
    return { catalogue, system, events, rows }
  }

  const segmentProgram = `
    const state = await tools.ego_state({});
    const p = await tools.ego_predict({skill:'navigate', x:1, y:0, yaw:0});
    const job = await tools.policy_run({implementationId:'can_policy', segmentId:'pick-can', instruction:'lift the can'});
    console.log(await tools.policy_status({jobId:job.jobId}));
  `
  fixture.reset('kitchen')
  const mixed = await run('mixed-policy', '混合策略', [program(segmentProgram)], { skillSessionId: 'hybrid' })
  assert.deepEqual(mixed.catalogue.policyImplementations, ['can_policy'])
  assert.match(mixed.system, /\bpolicy_run: \{/)
  assert.match(mixed.system, /\bpolicy_status: \{/)
  assert.deepEqual(fixture.calls.find(([path]) => path === '/ego/policy/run')[1], {
    sessionId: 'hybrid', taskId: 'policy-parent', owner: 'operator',
    implementationId: 'can_policy', segmentId: 'pick-can', instruction: 'lift the can',
  })
  assert.ok(fixture.calls.some(([path]) => path === '/ego/policy/status'))

  for (const readOnly of [false, true]) {
    fixture.reset('kitchen', { review: readOnly })
    const blocked = await run('replay-policy-' + readOnly, '重放策略程序', [program(segmentProgram)],
      { readOnly, skillSessionId: readOnly ? 'hybrid' : undefined })
    assert.ok(!blocked.catalogue.tools.includes('policy_run'))
    assert.ok(blocked.catalogue.tools.includes('ego_state'))
    assert.ok(!fixture.calls.some(([path]) => path === '/ego/policy/run' || path === '/skill/run'))
  }

  fixture.reset('kitchen')
  const kitchen = await run('cup-1', '把杯子放到餐桌上', [
    modelReply({ type: 'tool-call', id: 'outside-ptc', name: 'ego_state', arguments: '{}' }),
    program(`${find} ${compile}
      await tools.ego_explore({});
      const state = await tools.ego_state({});
      const p = await tools.ego_predict({skill:'navigate', x:1, y:0, yaw:0});
      await tools.skill_run({receipt:p.receipt});
      const entry = ${JSON.stringify(saved)};
      const move = new AsyncFunction('tools','args',entry.code);
      const result = await move(tools, {object:find(state,'cup'), support:find(state,'table')});
      if (result !== 'confirmed') throw new Error(result);
      const stored = await tools.capability_save(entry);
      console.log(result, stored.version);
    `),
  ])
  assert.ok(kitchen.rows.some(row => JSON.stringify(row).includes('UNKNOWN_TOOL')))
  assert.match(kitchen.system, /\bskill_run: \{/)
  assert.equal(kitchen.catalogue.groups.body_set_lift, 'direct')
  assert.deepEqual(fixture.placed(), { 'e:1': 'e:2' })
  assert.equal(fixture.calls.filter(([path]) => path === '/skill/status').length, 2)
  const storedPath = join(env.DSH_HOME, 'steward-capabilities', 'move_to_support.json')
  assert.equal(JSON.parse(await readFile(storedPath, 'utf8')).version, 1)

  fixture.reset('guests')
  const guests = await run('guests-1', '按家庭记忆招待 Alex：用木托盘端上奥利奥和雪碧，把书放到小边桌。', [program(`
    ${find} ${compile}
    await tools.ego_explore({});
    let state = await tools.ego_state({});
    if (!find(state,'tray') && find(state,'sofa')) {
      const p = await tools.ego_predict({skill:'navigate', x:1, y:0, yaw:0});
      await tools.skill_run({receipt:p.receipt});
      await tools.ego_explore({});
      state = await tools.ego_state({});
    }
    const list = await tools.capability_list({});
    const entry = await tools.capability_get({name:list.capabilities.find(cap=>cap.name==='move_to_support').name});
    const move = new AsyncFunction('tools','args',entry.code);
    for (const [object, support] of [['cookies','tray'],['soda','tray'],['book','sideTable']]) {
      if (await move(tools, {object:find(state,object), support:find(state,support)}) !== 'confirmed') {
        throw new Error('placement not confirmed');
      }
    }
    const improvedCode = entry.code.replace('{on:args.support}', '{on:args.support, offset:args.offset}');
    const improved = new AsyncFunction('tools','args',improvedCode);
    if (await improved(tools, {object:find(state,'soda'), support:find(state,'tray'), offset:[0.1,0]}) !== 'confirmed') {
      throw new Error('offset placement not confirmed');
    }
    const next = await tools.capability_save({ ...${JSON.stringify(saved)}, code:improvedCode,
      parameters:{...entry.parameters,offset:'Offset on support'} });
    console.log('improved version', next.version);
  `)])
  assert.deepEqual(guests.catalogue.tools, kitchen.catalogue.tools)
  assert.deepEqual(guests.catalogue.predictSkills, kitchen.catalogue.predictSkills)
  assert.deepEqual(fixture.placed(), { 'e:10': 'e:9', 'e:11': 'e:9', 'e:12': 'e:13' })
  assert.equal(fixture.calls.filter(([path]) => path === '/ego/explore').length, 2)
  const upgraded = JSON.parse(await readFile(storedPath, 'utf8'))
  assert.equal(upgraded.version, 2)
  assert.equal(upgraded.status, 'candidate')

  fixture.reset('kitchen', { review: true })
  const checkReview = program(`
    ${compile}
    await tools.ego_state({});
    const entry = await tools.capability_get({name:'move_to_support'});
    const move = new AsyncFunction('tools','args',entry.code);
    const blocked = [];
    for (const name of ['ego_explore','skill_run','body_stop','body_set_lift','body_execute_rab_actions']) {
      if (typeof tools[name] !== 'function') blocked.push(name);
    }
    try { await move(tools, {object:'e:1', support:'e:2'}); } catch { console.log('old program blocked', blocked); }
  `)
  const review = await run('review-1', '只读复查机器人，检查旧程序的运动入口。', [checkReview], { readOnly: true })
  for (const name of ['ego_explore', 'skill_run', 'body_stop', 'body_set_lift', 'body_execute_rab_actions']) {
    assert.ok(!review.catalogue.tools.includes(name), name)
    assert.doesNotMatch(review.system, new RegExp('\\b' + name + ': \\{'))
  }
  assert.ok(review.catalogue.tools.includes('skill_status') && review.catalogue.tools.includes('ego_motion_status'))
  assert.ok(review.rows.some(row => JSON.stringify(row).includes('old program blocked')))
  assert.deepEqual(fixture.calls.map(([path]) => path), ['/ego/control', '/ego/summary', '/ego/predict'])

  fixture.reset('kitchen', { review: true })
  const unreported = await run('review-unreported', '只读复查机器人，检查旧程序的运动入口。', [checkReview],
    { readOnly: true, reportTools: false })
  assert.doesNotMatch(unreported.system, /\bskill_run: \{/)
  assert.deepEqual(fixture.calls.map(([path]) => path), ['/ego/control', '/ego/summary', '/ego/predict'])

  fixture.reset('kitchen', { loseEvidence: true })
  const unknown = await run('unknown-1', '观察未确认的放置结果并淘汰旧程序。', [program(`
    ${compile}
    const entry = await tools.capability_get({name:'move_to_support'});
    const move = new AsyncFunction('tools','args',entry.code);
    console.log('placement ' + await move(tools, {object:'e:1',support:'e:2',offset:[0,0]}));
    await tools.capability_delete({name:'move_to_support', reason:'Test replacement'});
    try { await tools.capability_get({name:'move_to_support'}); } catch { console.log('retired entry missing'); }
  `)])
  assert.ok(unknown.rows.some(row => JSON.stringify(row).includes('placement unknown')),
    JSON.stringify(unknown.events.filter(event => event.type === 'tool_result').map(event => event.result)))
  assert.ok(unknown.rows.some(row => JSON.stringify(row).includes('retired entry missing')))
  await assert.rejects(readFile(storedPath), { code: 'ENOENT' })
})
