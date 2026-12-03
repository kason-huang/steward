import assert from 'node:assert/strict'
import { test } from 'node:test'
import './registered-profile-surface.mjs'
import { Context } from '@deepseek-ai/cordis'

for (const artifact of ['src/index.ts', 'lib/index.js']) {
  const { EgoRuntimeClient } = await import(new URL(`../packages/dsh-ego-runtime-client/${artifact}`, import.meta.url))
  const { apply } = await import(new URL(`../packages/dsh-tool-ego/${artifact}`, import.meta.url))
  const reflection = await import(new URL(`../packages/dsh-ego-reflection/${artifact}`, import.meta.url))
  for (const environment of [undefined, 'off', 'toy']) for (const runtime of ['off', 'toy']) {
    test(`${artifact}: environment=${environment ?? 'unset'}, runtime=${runtime}`, async t => {
      const previous = process.env.STEWARD_ASSEMBLY_PROFILE
      if (environment === undefined) delete process.env.STEWARD_ASSEMBLY_PROFILE
      else process.env.STEWARD_ASSEMBLY_PROFILE = environment
      t.after(() => {
        if (previous === undefined) delete process.env.STEWARD_ASSEMBLY_PROFILE
        else process.env.STEWARD_ASSEMBLY_PROFILE = previous
      })
      const calls = [], logs = [], registered = [], hooks = new Map()
      t.mock.method(console, 'error', message => logs.push(message))
      const identity = [[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]]
      const calibration = { stamp: 3, joint_encoders: {}, reference_camera: 'head_camera',
        calibration_source: 'rig_calibration', camera_axes: 'opencv_x_right_y_down_z_forward',
        views: { head_camera: { width: 8, height: 8, K: [[4,0,4],[0,4,4],[0,0,1]],
          camera_to_reference: identity, renderNearM: 0.01 } } }
      t.mock.method(globalThis, 'fetch', async (url, options) => {
        const path = new URL(url).pathname
        calls.push({ path, method: options.method, body: options.body })
        if (path === '/ego/control') return Response.json(runtime === 'toy' ? { owner: null, assemblyProfile: 'toy' } : { owner: null })
        if (path === '/ego/cameras/calibration') return Response.json(calibration)
        if (path === '/ego/explore') return Response.json({ id: 'job' })
        throw new Error(`unexpected request: ${path}`)
      })
      const ctx = new Context()
      t.after(() => ctx.fiber.dispose())
      const ego = new EgoRuntimeClient(ctx, { endpoint: 'http://ego.invalid', timeoutMs: 1000,
        cameraCaptureDir: 'unused', cameraMaxBytes: 1000 })
      const consumer = { ego, tools: { register: tool => { registered.push(tool); return () => {} } },
        on: (name, fn) => { const handlers = hooks.get(name) ?? []; handlers.push(fn); hooks.set(name, handlers) }, effect: fn => fn() }
      await Promise.all([apply(consumer), reflection.apply(consumer, reflection.Config({}))])
      const prediction = registered.find(tool => tool.name === 'ego_predict')
      assert.equal(prediction.parameters.properties.skill.enum.includes('complete_assembly'), runtime === 'toy')
      assert.equal(prediction.parameters.properties.skill.enum.includes('insert_screw_into_hole'), runtime === 'off')
      assert.equal(registered.some(tool => tool.name === 'ego_screw_holes'), runtime === 'off')
      assert.equal(await ego.assemblyProfile(), runtime)
      assert.deepEqual(calls, [{ path: '/ego/control', method: 'GET', body: undefined }])
      assert.equal(hooks.has('agent/turn-stopping'), runtime === 'toy')
      const mismatches = logs.filter(line => line.startsWith('STEWARD_HARNESS_PROFILE '))
      assert.equal(mismatches.length, (environment ?? 'off') === runtime ? 0 : 1)
      if (mismatches.length) assert.deepEqual(JSON.parse(mismatches[0].split(' ').slice(1).join(' ')),
        { environment: environment ?? 'off', runtime, selected: runtime })
      await ego.explore()
      assert.deepEqual(JSON.parse(calls.at(-1).body), runtime === 'toy' ? { timeoutS: 120 } : {})
      const parsed = await ego.cameraCalibration()
      assert.equal('stamp' in parsed, runtime === 'toy')
      assert.equal('renderNearM' in parsed.views.head_camera, runtime === 'toy')
      assert.equal(calls.filter(call => call.path === '/ego/control').length, 1)
      assert.equal(process.env.STEWARD_ASSEMBLY_PROFILE, environment)
    })
  }
  for (const response of [{ assemblyProfile: 'unsupported' }, { assemblyProfile: 1 }, { assemblyProfile: false }, { assemblyProfile: null }]) {
    test(`${artifact}: rejects invalid profile ${JSON.stringify(response)}`, async t => {
      t.mock.method(globalThis, 'fetch', async () => Response.json(response))
      const ctx = new Context(); t.after(() => ctx.fiber.dispose())
      const ego = new EgoRuntimeClient(ctx, { endpoint: 'http://ego.invalid', timeoutMs: 1000,
        cameraCaptureDir: 'unused', cameraMaxBytes: 1000 })
      const registered = []
      await assert.rejects(apply({ ego, effect: fn => fn(), tools: { register: tool => registered.push(tool) } }), /Unsupported Ego assembly profile/)
      assert.deepEqual(registered, [])
    })
  }
  for (const body of ['xlerobot', 'phyagent-piper', 'agibot-g1']) test(`${artifact}: discovers ${body} and forwards a common TCP request`, async t => {
    const calls = []
    const gripperReads = []
    const skills = body === 'phyagent-piper' ? ['pick', 'place'] : ['navigate', 'pick', 'place', 'look_around']
    const target = { position: [0.27, -0.155, 0.85], orientation: [0, 1, 0, 0] }
    const feedback = { id: 'command', state: 'reached', pose: target, stamp: 1, gripper: { holding: false } }
    const capabilities = { body, skills, ...(body === 'agibot-g1' ? { rabTimingIssue: null } : {}), cameras: ['camera'], arms: [{ id: 'working' }],
      s0Tools: { ego_gripper_pose: 'read', body_set_pose: 'control', body_set_gripper: 'control',
        ...(body === 'phyagent-piper' ? { body_set_joints: 'control' } : {}),
        ...(body === 'agibot-g1' ? { body_move_base: 'control', body_set_lift: 'control',
          body_execute_rab_actions: 'control' } : {}) },
      tcp: { frame: 'base', orientationOrder: 'wxyz' } }
    t.mock.method(globalThis, 'fetch', async (url, options) => {
      const { pathname: path, searchParams } = new URL(url)
      if (path === '/ego/control') return Response.json({ owner: null, capabilities })
      if (path === '/ego/gripper/pose') {
        const side = searchParams.get('arm')
        gripperReads.push(side)
        const identity = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
        const joints = side === 'right' ? ['idx01_body_joint1', 'idx02_body_joint2',
          ...Array.from({ length: 7 }, (_, index) => `idx${61 + index}_arm_r_joint${index + 1}`)] : ['lift', 'reach']
        return Response.json({ stamp: 1, pose_source: 'joint_encoders_and_robot_model', gripper_frame: 'gripper',
          gripper_link: `steward_${side ?? 'left'}_tcp`, gripper_axes: 'x_forward_y_left_z_up',
          camera_axes: 'opencv_x_right_y_down_z_forward', gripper_to_base: identity, gripper_to_camera: { head_camera: identity },
          joint_positions: Object.fromEntries(joints.map(joint => [joint, 0])), tcp_pose: target })
      }
      assert.equal(path, '/ego/body/command')
      calls.push(JSON.parse(options.body))
      return Response.json(feedback)
    })
    const ctx = new Context()
    t.after(() => ctx.fiber.dispose())
    const config = { endpoint: 'http://ego.invalid', timeoutMs: 1000, owner: 'operator',
      taskId: 'task', intentRevision: 'revision' }
    const ego = new EgoRuntimeClient(ctx, config)
    const registered = []
    await apply({ ego, effect: fn => fn(), tools: { register: tool => registered.push(tool) } })
    assert.deepEqual(registered.filter(tool => tool.name.startsWith('body_set_')).map(tool => tool.name),
      [...(body === 'agibot-g1' ? ['body_set_lift'] : []), 'body_set_pose', 'body_set_gripper'])
    const poseTool = registered.find(tool => tool.name === 'body_set_pose')
    const execution = { signal: new AbortController().signal }
    assert.deepEqual(await poseTool.execute(target, execution), feedback)
    assert.deepEqual(calls, [{ pose: target, owner: 'operator', taskId: 'task', intentRevision: 'revision' }])
    const description = await registered.find(tool => tool.name === 'ego_capabilities').execute({}, execution)
    assert.equal(description.body, body)
    assert.deepEqual(description.skills, skills)
    assert.equal(description.s0Tools.body_set_joints, undefined)
    assert.deepEqual(registered.find(tool => tool.name === 'ego_predict').parameters.properties.skill.enum.sort(),
      skills.filter(skill => skill !== 'look_around').sort())
    assert.equal(registered.some(tool => tool.name === 'ego_explore'), body !== 'phyagent-piper')
    if (body === 'phyagent-piper') {
      const debugTools = []
      await apply({ ego, effect: fn => fn(), tools: { register: tool => debugTools.push(tool) } },
        { allowDirectS0: true })
      assert.ok(debugTools.some(tool => tool.name === 'body_set_joints'))
    }
    if (body === 'agibot-g1') {
      const base = registered.find(tool => tool.name === 'body_move_base')
      assert.deepEqual(await base.execute({ forwardM: 0.05, leftM: 0, yawRad: 0 }, execution), feedback)
      assert.deepEqual(calls.at(-1), { baseDelta: [0.05, 0, 0], owner: 'operator', taskId: 'task', intentRevision: 'revision' })
      const rabActions = { episode_id: 'episode', expected_step: 0, time_s: 0, actions: [Array(22).fill(0)] }
      await registered.find(tool => tool.name === 'body_execute_rab_actions').execute(rabActions, execution)
      assert.deepEqual(calls.at(-1), { rabActions, owner: 'operator', taskId: 'task', intentRevision: 'revision' })
      const lift = registered.find(tool => tool.name === 'body_set_lift')
      await lift.execute({ liftM: 0.45 }, execution)
      assert.deepEqual(calls.at(-1), { liftM: 0.45, owner: 'operator', taskId: 'task', intentRevision: 'revision' })
      assert.deepEqual(poseTool.parameters.properties.arm.enum, ['left', 'right'])
      await poseTool.execute({ ...target, arm: 'right' }, execution)
      assert.deepEqual(calls.at(-1), { pose: target, arm: 'right', owner: 'operator', taskId: 'task', intentRevision: 'revision' })
      await registered.find(tool => tool.name === 'body_set_gripper').execute({ action: 'close', arm: 'right' }, execution)
      assert.deepEqual(calls.at(-1), { gripper: 'close', arm: 'right', owner: 'operator', taskId: 'task', intentRevision: 'revision' })
      const gripperPose = registered.find(tool => tool.name === 'ego_gripper_pose')
      const rightPose = await gripperPose.execute({ arm: 'right' }, execution)
      assert.equal(rightPose.gripper_link, 'steward_right_tcp')
      assert.deepEqual(rightPose.tcp_pose, target)
      assert.equal(rightPose.joint_positions.idx67_arm_r_joint7, 0)
      assert.equal((await gripperPose.execute({}, execution)).gripper_link, 'steward_left_tcp')
      assert.deepEqual(gripperReads, ['right', null])
    }

    const readOnlyContext = new Context()
    t.after(() => readOnlyContext.fiber.dispose())
    const readOnly = new EgoRuntimeClient(readOnlyContext, { ...config, readOnly: true })
    const restricted = []
    await apply({ ego: readOnly, effect: fn => fn(), tools: { register: tool => restricted.push(tool) } }, { allowDirectS0: true })
    assert.ok(!restricted.some(tool => tool.name.startsWith('body_set_')
      || tool.name === 'body_move_base' || tool.name === 'body_execute_rab_actions'))
    const readOnlyDescription = await restricted.find(tool => tool.name === 'ego_capabilities').execute({}, execution)
    assert.deepEqual(readOnlyDescription.s0Tools, { ego_gripper_pose: 'read' })
    assert.throws(() => readOnly.directBody({ pose: target }), /only permits observation/)
    assert.equal(calls.length, body === 'agibot-g1' ? 6 : 1)
  })
  test(`${artifact}: rejects malformed capability declarations before registration`, async t => {
    const base = { body: 'agibot-g1', skills: [], cameras: [], arms: [], s0Tools: {} }
    for (const fields of [{ skills: 'pick' }, { s0Tools: { body_set_pose: 'unsafe' } },
      { skillStatus: 'yes' }, { rabTimingIssue: 'unknown_clock' }]) {
      const ctx = new Context()
      t.after(() => ctx.fiber.dispose())
      const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({ capabilities: { ...base, ...fields } }))
      const ego = new EgoRuntimeClient(ctx, { endpoint: 'http://ego.invalid', timeoutMs: 1000 })
      await assert.rejects(apply({ ego, effect: () => assert.fail('invalid capabilities registered a tool') }), /Invalid (Ego capabilities response|S0 access mode)/)
      fetch.mock.restore()
    }
  })
  test(`${artifact}: connection failure prevents registration instead of guessing`, async t => {
    t.mock.method(globalThis, 'fetch', async () => { throw Error('unavailable') })
    const ctx = new Context(); t.after(() => ctx.fiber.dispose())
    const ego = new EgoRuntimeClient(ctx, { endpoint: 'http://ego.invalid', timeoutMs: 1000,
      cameraCaptureDir: 'unused', cameraMaxBytes: 1000 })
    const registered = []
    await assert.rejects(apply({ ego, effect: fn => fn(), tools: { register: tool => registered.push(tool) } }), /unavailable/)
    assert.deepEqual(registered, [])
  })
}
