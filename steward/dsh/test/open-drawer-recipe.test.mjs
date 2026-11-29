import assert from 'node:assert/strict'
import { test } from 'node:test'
import { taskSpecifics } from '@steward/dsh-tool-ego-capabilities'
import { openDrawerRecipe } from '../recipes/open-drawer-and-observe.mjs'

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const run = new AsyncFunction('tools', 'args', openDrawerRecipe.code)
const args = { target: 'e:14', minOpeningM: 0.1, maxObservationAgeS: 2, timeoutS: 10 }

function fixture({ state = 'ready', skills = ['open'], feasible = true, withinRiskLimit = true,
  jobState = 'succeeded', openingM = 0.2, lastSeenAgoS = 0, contents = true } = {}) {
  const calls = []
  const drawer = { id: args.target, category: 'drawer', openingM: 0, lastSeenAgoS: 0 }
  let opened = false
  const tools = {
    ego_capabilities: async () => ({ skills }),
    ego_motion_status: async () => ({ state }),
    ego_observe: async () => ({ visible: [] }),
    ego_state: async () => ({ t: opened ? 4 : 1, self: { holding: null }, objects: opened
      ? [{ ...drawer, openingM, lastSeenAgoS }, ...(contents ? [
          { id: 'e:18', category: 'box', color: 'black', on: args.target, lastSeenAgoS: 0 },
          { id: 'e:19', category: 'cup', on: args.target, lastSeenAgoS: 5 },
        ] : [])]
      : [drawer] }),
    ego_predict: async input => {
      calls.push(['predict', input])
      return { receipt: 'open-receipt', feasible, withinRiskLimit, issues: ['blocked'] }
    },
    skill_run: async input => {
      calls.push(['run', input])
      opened = true
      return { job: 'open-job', state: jobState, message: 'base stalled' }
    },
  }
  return { calls, tools }
}

test('the saved drawer recipe confirms opening and filters old contents', async () => {
  const { calls, tools } = fixture()
  assert.deepEqual(taskSpecifics(openDrawerRecipe.code, 6), [])
  assert.deepEqual(await run(tools, args), { target: args.target, job: 'open-job', openingM: 0.2,
    contents: [{ id: 'e:18', category: 'box', color: 'black' }], contentsEvidence: 'observed-objects' })
  assert.deepEqual(calls, [['predict', { skill: 'open', target: args.target }],
    ['run', { receipt: 'open-receipt', wait: true, timeoutS: 10 }]])
})

test('an unsupported body, motion hold or rejected receipt prevents dispatch', async () => {
  for (const [options, error] of [[{ skills: [] }, /does not advertise/], [{ state: 'held' }, /Motion is held/],
    [{ feasible: false }, /Opening was refused/], [{ withinRiskLimit: false }, /Opening was refused/]]) {
    const { calls, tools } = fixture(options)
    await assert.rejects(run(tools, args), error)
    assert.ok(calls.every(([name]) => name === 'predict'))
  }
})

test('a stalled job or stale opening stops after one dispatch', async () => {
  for (const [options, error] of [[{ jobState: 'failed' }, /base stalled/],
    [{ openingM: 0 }, /opening is unverified/], [{ lastSeenAgoS: 3 }, /opening is unverified/]]) {
    const { calls, tools } = fixture(options)
    await assert.rejects(run(tools, args), error)
    assert.equal(calls.filter(([name]) => name === 'run').length, 1)
  }
})

test('missing content evidence is reported as unconfirmed', async () => {
  const { tools } = fixture({ contents: false })
  const result = await run(tools, args)
  assert.deepEqual(result.contents, [])
  assert.equal(result.contentsEvidence, 'unconfirmed')
})
