/** Tools offered when the bound PandaOmron runtime opts into learned control. */
import type { Context } from '@deepseek-ai/cordis'
import { defineTool, type InferValue, type ToolDefinition, type ToolRunContext } from '@deepseek-ai/dsh-tools'
import type { EgoService, JsonObject, PolicyService, PredictionReceipt } from '@steward/dsh-ego'

const schema = { type: 'json' } as const
type Json = InferValue<typeof schema>
type CameraImage = Awaited<ReturnType<Context['attachments']['saveImage']>>

function json(value: JsonObject): Json {
  return JSON.parse(JSON.stringify(value)) as Json
}

const output = {
  schema,
  render: (_a: unknown, value: Json) => [{ type: 'text' as const, text: JSON.stringify(value) }],
}

const visualOutput = {
  schema,
  render: (_a: unknown, value: Json) => {
    const { cameraImage, ...result } = value as { cameraImage?: CameraImage }
    return [
      ...output.render(_a, result),
      ...(cameraImage ? [{ type: 'image' as const, attachment: cameraImage }] : []),
    ]
  },
}

// The job result is authoritative even if an independent camera request fails during handoff.
async function withView(policy: PolicyService, result: JsonObject, exec: ToolRunContext): Promise<Json> {
  try {
    const { agent, signal } = exec
    if (!agent) throw new Error('No model session available')
    const attachments = agent.ctx.get('attachments')
    const route = agent.session.requestHeader()?.config ?? agent.options
    if (!route.provider || !route.model) throw new Error('No model selected')
    const model = await agent.ctx.llm.resolveModelInfo(route.provider, route.model, signal)
    if (!model.inputModalities?.includes('image')) return json({ ...result, imageUnavailable: 'Text-only model' })
    if (!attachments) throw new Error('No image attachment storage')
    const { jpeg, stamp, episode } = await policy.view(signal)
    if (result.episode !== undefined && result.episode !== episode) throw new Error('Camera episode changed')
    const bytes = Buffer.from(jpeg, 'base64')
    const { maxImageBytes, maxMessageImageBytes } = attachments.imageLimits
    if (bytes.length > Math.min(maxImageBytes, maxMessageImageBytes) || bytes.toString('base64') !== jpeg) {
      throw new Error('Invalid or oversized camera image')
    }
    const cameraImage = await attachments.saveImage({ data: bytes, mediaType: 'image/jpeg', name: 'pandaomron.jpg' })
    return json({ ...result, view: { stamp, episode, cameras: ['left', 'right', 'wrist'] }, cameraImage })
  } catch (error) {
    exec.signal.throwIfAborted()
    return json({ ...result, imageUnavailable: (error as Error).message })
  }
}

const job = { type: 'string', required: true, description: 'Job ID from policy_execute.' } as const

/**
 * Keep the ordinary navigation receipt path and expose policy control separately.
 * @param ego - instance-bound client.
 * @param policy - operations admitted by the runtime.
 * @param base - standard skills and observation tools.
 * @param receiptView - model-facing navigation receipt projection.
 * @returns the tools supported by this runtime.
 */
export function policyTools(ego: EgoService, policy: PolicyService, base: ToolDefinition[],
  receiptView: (receipt: PredictionReceipt) => JsonObject): ToolDefinition[] {
  const shared = ['ego_state', 'ego_query', 'skill_run', 'skill_status', 'body_stop', 'report_problem']
  const descriptions: Record<string, string> = {
    ego_state: 'Read self.x and self.y in metres, self.yawDeg in degrees, and estimated objects. '
      + 'Save the starting pose if you need to return. Use ego_observe for fresh camera evidence.',
    skill_run: 'Execute one feasible navigation receipt, waiting for completion unless wait=false. '
      + 'A wait timeout leaves navigation active. Check skill_status before starting another movement.',
  }
  return [
    ...base.filter(tool => shared.includes(tool.name)).map(tool => descriptions[tool.name]
      ? { ...tool, description: descriptions[tool.name] } : tool),
    defineTool({
      name: 'ego_predict',
      description: 'Predict a local navigation path up to 5 m away. Use skill_run with this receipt if feasible. '
        + 'After policy motion get a new pose and predict again. Use policy_execute for manipulation.',
      parameters: {
        skill: { type: 'string', required: true, enum: ['navigate'] },
        x: { type: 'number', required: true, description: 'Map x in metres.' },
        y: { type: 'number', required: true, description: 'Map y in metres.' },
        yaw: { type: 'number', description: 'Absolute heading in radians. Defaults to current heading.' },
      },
      output,
      async execute({ skill, ...params }, exec) {
        return json(receiptView(await ego.predict(skill, params, exec.signal)))
      },
    }),
    defineTool({
      name: 'ego_observe',
      description: 'Read detections, then inspect the latest left, right and wrist cameras. Return from run_code to see the image.',
      parameters: {},
      output: visualOutput,
      execute: async (_args, exec) => withView(policy, await ego.observe(exec.signal), exec),
    }),
    defineTool({
      name: 'policy_list',
      description: 'Read the configured policies, their capabilities, default and availability for this robot.',
      parameters: {},
      output,
      execute: async (_args, exec) => json(await policy.list(exec.signal)),
    }),
    defineTool({
      name: 'policy_execute',
      description: 'Start one manipulation asynchronously. The policy controls arm, gripper, torso and base exclusively. '
        + 'Use policy_wait to inspect progress and policy_stop when done or before switching skills.',
      parameters: {
        instruction: { type: 'string', required: true, description: 'One short English manipulation instruction.' },
        policy: { type: 'string', description: 'Policy ID from policy_list. Omit for the default.' },
        max_steps: { type: 'integer', description: 'Positive control step limit. Omit for the configured limit.' },
      },
      output,
      async execute({ instruction, policy: id, max_steps }, exec) {
        if (!instruction.trim() || (id !== undefined && !id.trim())) throw new Error('Empty instruction or policy ID')
        if (max_steps !== undefined && (!Number.isSafeInteger(max_steps) || max_steps < 1)) throw new Error('Invalid max_steps')
        return json(await policy.execute(instruction, id, max_steps, exec.signal))
      },
    }),
    defineTool({
      name: 'policy_status',
      description: 'Read policy job progress immediately. Job state alone cannot verify manipulation success.',
      parameters: { job_id: job },
      output,
      execute: async ({ job_id }, exec) => json(await policy.status(job_id, exec.signal)),
    }),
    defineTool({
      name: 'policy_wait',
      description: 'Wait up to timeout real seconds or until this job ends. A timeout leaves it running. '
        + 'Return from run_code to inspect the camera image, then decide whether to wait or stop.',
      parameters: { job_id: job, timeout: { type: 'number', required: true, description: 'Wall seconds to wait.' } },
      output: visualOutput,
      async execute({ job_id, timeout }, exec) {
        if (!Number.isFinite(timeout) || timeout < 0) throw new Error('Invalid wait timeout')
        return withView(policy, await policy.wait(job_id, timeout, exec.signal), exec)
      },
    }),
    defineTool({
      name: 'policy_stop',
      description: 'Cancel only this policy job at a control step boundary. Verify the resulting camera image. '
        + 'Do not start another motion until this job is terminal.',
      parameters: { job_id: job },
      output: visualOutput,
      execute: async ({ job_id }, exec) => withView(policy, await policy.stop(job_id, exec.signal), exec),
    }),
  ]
}
