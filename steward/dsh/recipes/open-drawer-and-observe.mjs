/** Build a recipe from the body-independent Ego tools. */
async function openDrawerAndObserve(tools, args) {
  const { target, minOpeningM, maxObservationAgeS, timeoutS } = args
  if (typeof target !== 'string' || !target || !Number.isFinite(minOpeningM) || minOpeningM <= 0
    || !Number.isFinite(maxObservationAgeS) || maxObservationAgeS <= 0
    || !Number.isFinite(timeoutS) || timeoutS <= 0) {
    throw new Error('Supply a drawer id, minimum opening in metres, maximum observation age and job timeout in seconds.')
  }

  const capabilities = await tools.ego_capabilities({})
  if (!capabilities.skills.includes('open')) throw new Error('This body does not advertise the open skill.')

  const requireReady = async () => {
    const motion = await tools.ego_motion_status({})
    if (motion.state !== 'ready') throw new Error(`Motion is ${motion.state}. Ask the operator to review the robot.`)
  }
  const findDrawer = state => state.objects.find(object => object.id === target && object.category === 'drawer')
  const recent = object => Number.isFinite(object?.lastSeenAgoS) && object.lastSeenAgoS <= maxObservationAgeS

  await requireReady()
  await tools.ego_observe({})
  const before = await tools.ego_state({})
  const drawer = findDrawer(before)
  if (!recent(drawer) || !Number.isFinite(drawer.openingM)) {
    throw new Error('The selected drawer needs a recent observation and a measured opening.')
  }
  if (before.currentSkill?.state === 'running') throw new Error('Wait for the active skill to finish.')

  let job = null
  if (drawer.openingM < minOpeningM) {
    if (before.self.holding != null) throw new Error('The working gripper must be empty.')
    const receipt = await tools.ego_predict({ skill: 'open', target })
    if (!receipt.feasible || !receipt.withinRiskLimit) {
      const blockers = (receipt.blockers ?? []).map(blocker => blocker.id).join(', ')
      throw new Error(`Opening was refused: ${receipt.issues.join(', ')}${blockers ? ` (blockers: ${blockers})` : ''}`)
    }
    await requireReady()
    job = await tools.skill_run({ receipt: receipt.receipt, wait: true, timeoutS })
    if (job.state !== 'succeeded') throw new Error(`Open job ${job.job} ended ${job.state}: ${job.message}`)
  }

  await requireReady()
  await tools.ego_observe({})
  const after = await tools.ego_state({})
  const observed = findDrawer(after)
  const newer = recent(observed) && after.t - observed.lastSeenAgoS > before.t - drawer.lastSeenAgoS
  if (!recent(observed) || !(observed.openingM >= minOpeningM) || (job && !newer)) {
    throw new Error('The drawer opening is unverified. Observe again before issuing another motion.')
  }

  const contents = after.objects.filter(object => object.on === target && recent(object))
    .map(({ id, category, color }) => ({ id, category, color }))
  return { target, job: job?.job ?? null, openingM: observed.openingM,
    contents, contentsEvidence: contents.length ? 'observed-objects' : 'unconfirmed' }
}

/** CapabilityStore input. The stored code runs with the supplied Ego tools and arguments. */
export const openDrawerRecipe = {
  name: 'open_drawer_and_observe',
  layer: 'recipe',
  description: 'Open the selected drawer with its native S1 skill and report a measured opening and observed contents.',
  requires: 'The body advertises open, motion is ready, and the selected drawer has recent Ego evidence. An opening motion requires an empty working gripper.',
  ensures: 'A recent Ego observation confirms the requested minimum opening. Confirmed contents are listed and missing evidence is reported as unconfirmed.',
  parameters: {
    target: 'Current Ego ID of the selected drawer.',
    minOpeningM: 'Minimum observed opening in metres required by the task.',
    maxObservationAgeS: 'Maximum age in simulation seconds for drawer and content observations.',
    timeoutS: 'Maximum wait for the single open job in seconds.',
  },
  code: `return (${openDrawerAndObserve.toString()})(tools, args)`,
}
