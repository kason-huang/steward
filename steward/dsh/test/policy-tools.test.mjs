import assert from 'node:assert/strict'
import { test } from 'node:test'
import { Context } from '@deepseek-ai/cordis'
import { EgoRuntimeClient } from '@steward/dsh-ego-runtime-client'
import { reviewExecution } from '@steward/dsh-robot-safety'
import { apply } from '@steward/dsh-tool-ego'

const endpoint = 'http://ego.invalid'
const image = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0xff, 0xd9])
const ref = { attachmentId: 'camera1', mediaType: 'image/jpeg', width: 768, height: 256, bytes: image.length }

async function fixture(t, body = {}) {
  const control = { policyEnabled: true, owner: 'operator' }
  const view = { jpeg: image.toString('base64'), stamp: 2.25, episode: 3 }
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    const path = new URL(url).pathname
    const payload = options.body && JSON.parse(options.body)
    calls.push([options.method, path, payload])
    if (path === '/ego/control' || path === '/instance/P1/ego/control') return Response.json(control)
    if (path === '/ego/body') return Response.json({
      policyEnabled: true, instance: 'P1', embodiment: 'robocasa-panda-omron', ...body,
    })
    if (path === '/instance/P1/ego/observe') return Response.json({ objects: [{ category: 'cabinet' }] })
    if (path === '/instance/P1/ego/predict') return Response.json({ ...payload, plan: {} })
    if (path === '/instance/P1/ego/policy/list') return Response.json({ default: 'vla', policies: [] })
    if (path === '/instance/P1/ego/policy/view') return Response.json(view)
    if (/^\/instance\/P1\/ego\/policy\/(execute|status|wait|stop)$/.test(path)) return Response.json({
      job_id: 'policy-1', state: path.endsWith('/stop') ? 'stopped' : 'running', episode: 3,
    })
    throw new Error('Unexpected call: ' + path)
  })
  const ctx = new Context()
  t.after(() => ctx.fiber.dispose())
  const ego = new EgoRuntimeClient(ctx, { endpoint, owner: 'operator', timeoutMs: 5000, cameraMaxBytes: 500 })
  const tools = {}
  await apply({ ego, tools: { register: tool => { tools[tool.name] = tool } } })
  const saved = []
  const attachments = {
    imageLimits: { maxImageBytes: 128, maxMessageImageBytes: 256 },
    saveImage: async ({ data }) => { saved.push(data); return ref },
  }
  const agent = { session: { requestHeader: () => ({ config: { provider: 'test', model: 'vision' } }) },
    ctx: { get: key => key === 'attachments' && attachments,
      llm: { resolveModelInfo: async () => ({ inputModalities: ['text', 'image'] }) } } }
  const run = (name, args = {}) => tools[name].execute(args, { agent, name, arguments: args, signal: AbortSignal.timeout(5000) })
  return { ego, tools, calls, run, control, saved, view, agent }
}

test('only the native enabled body registers policy operations, with navigation-only prediction', async t => {
  const { tools, run, calls } = await fixture(t)
  assert.deepEqual(Object.keys(tools).filter(k => k.startsWith('policy_')).sort(),
    ['policy_execute', 'policy_list', 'policy_status', 'policy_stop', 'policy_wait'])
  assert.deepEqual(tools.ego_predict.parameters.properties.skill.enum, ['navigate'])
  await assert.rejects(async () => run('ego_predict', { skill: 'pick', x: 1, y: 2 }), { name: 'ToolArgsError' })
  await run('ego_predict', { skill: 'navigate', x: 1, y: 2 })
  assert.deepEqual(calls.at(-1), ['POST', '/instance/P1/ego/predict', { skill: 'navigate', params: { x: 1, y: 2 } }])
  assert.equal((await run('policy_list')).default, 'vla')
  assert.deepEqual(calls.at(-1), ['GET', '/instance/P1/ego/policy/list', undefined])
})

test('refuse conflicting discovery flags on a non-PandaOmron body', async t => {
  await assert.rejects(fixture(t, { embodiment: 'steward-bot' }), /native PandaOmron/)
})

test('recheck ownership before policy_execute and forward only configured control owner', async t => {
  const { ego, control, run, calls } = await fixture(t)
  const exec = { name: 'policy_execute', arguments: { instruction: 'Open the door' }, signal: AbortSignal.timeout(3000) }
  assert.equal(await reviewExecution(ego, exec, 0.35), undefined)
  const args = { ...exec.arguments, policy: 'vla', max_steps: 99 }
  await run('policy_execute', args)
  assert.deepEqual(calls.at(-1), ['POST', '/instance/P1/ego/policy/execute', { ...args, owner: 'operator' }])
  await assert.rejects(async () => run('policy_execute', { ...args, max_steps: 0 }), /max_steps/)
  control.owner = 'another-agent'
  assert.equal((await reviewExecution(ego, exec, 0.35)).kind, 'deny')
  assert.equal((await reviewExecution({}, exec, 0.35)).kind, 'deny')
})

test('wait and stop return timestamped attachments, status is cheap and view failures preserve stop state', async t => {
  const { tools, run, calls, saved, view } = await fixture(t)
  const job = { job_id: 'policy-1' }
  await run('policy_status', job)
  assert.deepEqual(calls.at(-1), ['POST', '/instance/P1/ego/policy/status', job])
  const wait = await run('policy_wait', { ...job, timeout: 0.5 })
  assert.deepEqual(calls.at(-2), ['POST', '/instance/P1/ego/policy/wait', { ...job, timeout: 0.5 }])
  assert.equal(wait.state, 'running')
  assert.equal(wait.view.stamp, 2.25)
  const blocks = tools.policy_wait.output.render(job, wait)
  assert.deepEqual(blocks[1], { type: 'image', attachment: ref })
  assert.doesNotMatch(blocks[0].text, /jpeg|attachmentId/)
  const stop = await run('policy_stop', job)
  assert.equal(stop.state, 'stopped')
  assert.deepEqual(calls.at(-2), ['POST', '/instance/P1/ego/policy/stop', { ...job, owner: 'operator' }])
  assert.deepEqual(saved, [image, image])
  view.episode = 4
  const stale = await run('policy_stop', job)
  assert.equal(stale.state, 'stopped')
  assert.match(stale.imageUnavailable, /episode changed/)
  assert.equal(stale.cameraImage, undefined)
})

test('observe preserves detections, text-only sessions skip camera fetch and report missing evidence', async t => {
  const { run, agent, calls } = await fixture(t)
  const observed = await run('ego_observe')
  assert.equal(observed.objects[0].category, 'cabinet')
  assert.equal(observed.cameraImage.mediaType, 'image/jpeg')
  agent.ctx.llm.resolveModelInfo = async () => ({ inputModalities: ['text'] })
  const result = await run('policy_wait', { job_id: 'policy-1', timeout: 1 })
  assert.equal(result.state, 'running')
  assert.match(result.imageUnavailable, /Text-only/)
  assert.equal(calls.at(-1)[1], '/instance/P1/ego/policy/wait')
})
