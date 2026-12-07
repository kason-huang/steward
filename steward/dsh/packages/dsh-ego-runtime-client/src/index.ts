/**
 * Service Provider of `ctx.ego` that calls the robot-local Ego API of a Steward Ego Runtime.
 * @module @steward/dsh-ego-runtime-client
 */

import type { Context } from '@deepseek-ai/cordis'
import z from '@deepseek-ai/schemastery'
import { EgoError, EgoService } from '@steward/dsh-ego'
import type { Annotation, Forgetting, Candidate, CandidateQuery, DirectBodyCommand, EgoCapabilities, EgoQuery, FailureReport, Reflection, EgoSkill, FaceMatchResult, InspectResult, JsonObject, PredictionReceipt, ProblemReport, SkillJob, RecordingId } from '@steward/dsh-ego'
import { saveCameraCapture } from './camera-capture.ts'
import { object, parseCameraCalibration, parseGripperPose } from './sensor-packet.ts'
import { reportSessionTools } from './session-tools.ts'
import { baseUrl, HttpJsonError, requestJson } from '@steward/http-json'

/** Validated plugin configuration. */
export interface Config {
  /** Base URL of the robot's Ego API. */
  endpoint: string
  /** Deadline for ordinary requests in milliseconds. */
  timeoutMs: number
  /** Directory for saved camera evidence relative to the robot workspace. */
  cameraCaptureDir: string
  /** Maximum decoded JPEG bytes in one camera snapshot. */
  cameraMaxBytes: number
  /** Control owner sent with skill and explore requests. */
  owner?: string
  /** Task revision captured for this model turn. */
  intentRevision?: string
  /** Route background job events to the current Harness task. */
  taskId?: string
  /** Deny motion calls from an automatic protection review. */
  readOnly?: boolean
  skillSessionId?: string
}

/** `ctx.ego` provider backed by HTTP calls to the Ego API. */
export class EgoRuntimeClient extends EgoService {
  static Config = z.object({
    endpoint: z.string().default('http://127.0.0.1:7420'),
    timeoutMs: z.number().min(100).default(15_000),
    cameraCaptureDir: z.string().default('var/camera-captures'),
    cameraMaxBytes: z.number().min(1).default(16 * 1024 * 1024),
    owner: z.string(),
    intentRevision: z.string(),
    taskId: z.string(),
    skillSessionId: z.string(),
    readOnly: z.boolean().default(false),
  })

  private readonly base: string
  private profileRequest?: Promise<'off' | 'toy'>
  private profile: 'off' | 'toy' = process.env.STEWARD_ASSEMBLY_PROFILE === 'toy' ? 'toy' : 'off'
  private bodyCapabilities?: EgoCapabilities

  constructor(ctx: Context, readonly config: Config) {
    super(ctx)
    this.base = baseUrl(config.endpoint)
    if (process.env.STEWARD_CONSOLE_SESSION_TOOLS === '1') {
      reportSessionTools(ctx, config.readOnly === true, process.env.STEWARD_CONSOLE_TURN_ID)
    }
  }

  /** Whether motion is blocked in this session, including with legacy robot descriptors. */
  override get readOnly(): boolean {
    return this.config.readOnly === true
  }

  /** Resolve and cache the profile from the runtime's unrecorded control response. */
  override assemblyProfile(): Promise<'off' | 'toy'> {
    return this.profileRequest ??= this.readAssemblyProfile()
  }

  private async readAssemblyProfile(): Promise<'off' | 'toy'> {
    const { skillSessionId, taskId } = this.config
    const query = skillSessionId && taskId ? '?' + new URLSearchParams({ sessionId: skillSessionId, taskId }) : ''
    const response = await this.call<JsonObject>('GET', '/ego/control' + query)
    if (skillSessionId && !Array.isArray(object(response.capabilities).configuredSkills)) {
      throw new EgoError('Missing task-scoped skill configuration in the Ego response')
    }
    if (response.capabilities !== undefined) {
      const value = object(response.capabilities)
      const { body, skills, cameras, arms, tcp, skillStatus, rabTimingIssue, navigationStation } = value
      const tools = object(value.s0Tools)
      if (typeof body !== 'string'
        || !Array.isArray(skills) || !skills.every(item => typeof item === 'string')
        || !Array.isArray(cameras) || !cameras.every(item => typeof item === 'string')
        || !Array.isArray(arms)
        || (skillStatus !== undefined && typeof skillStatus !== 'boolean')
        || (rabTimingIssue !== undefined && rabTimingIssue !== null &&
          rabTimingIssue !== 'freeze_idle' && rabTimingIssue !== 'timestep')) throw new EgoError('Invalid Ego capabilities response')
      const s0Tools: EgoCapabilities['s0Tools'] = {}
      for (const [name, access] of Object.entries(tools)) {
        if (access !== 'read' && access !== 'control') throw new EgoError('Invalid S0 access mode')
        if (access === 'read' || !this.config.readOnly) s0Tools[name] = access
      }
      this.bodyCapabilities = { body, skills, cameras, arms: arms.map(object), s0Tools, readOnly: this.config.readOnly,
        ...(Array.isArray(value.configuredSkills) ? { configuredSkills: value.configuredSkills.map(object) } : {}),
        ...(tcp === undefined ? {} : { tcp: object(tcp) }),
        ...(navigationStation === undefined ? {} : { navigationStation: object(navigationStation) }),
        ...(skillStatus === undefined ? {} : { skillStatus }),
        ...(rabTimingIssue === undefined ? {} : { rabTimingIssue }) }
    }
    const profile = response.assemblyProfile === undefined ? 'off' : response.assemblyProfile
    if (profile !== 'off' && profile !== 'toy') throw new EgoError('Unsupported Ego assembly profile')
    const environment = process.env.STEWARD_ASSEMBLY_PROFILE || 'off'
    if (environment !== profile) {
      console.error('STEWARD_HARNESS_PROFILE ' + JSON.stringify({ environment, runtime: profile, selected: profile }))
    }
    this.profile = profile
    return profile
  }

  /**
   * Discover body and sensor capabilities from the runtime's control response.
   * @returns the connected body descriptor filtered by the session's S0 permissions.
   */
  override async capabilities(): Promise<EgoCapabilities | undefined> {
    await this.assemblyProfile()
    return this.bodyCapabilities
  }

  private async call<T>(method: 'GET' | 'POST', path: string, body?: unknown, signal?: AbortSignal,
    timeoutMs = this.config.timeoutMs): Promise<T> {
    try {
      return await requestJson<T>(this.base, method, path, body, { signal, timeoutMs })
    } catch (error) {
      if (error instanceof HttpJsonError) throw new EgoError(error.message, error.status)
      throw error
    }
  }

  summary(signal?: AbortSignal): Promise<JsonObject> {
    return this.call('GET', '/ego/summary', undefined, signal)
  }

  async query(query: EgoQuery, signal?: AbortSignal): Promise<JsonObject[]> {
    const params = new URLSearchParams()
    if (query.category) params.set('category', query.category)
    if (query.near) params.set('near', query.near)
    if (query.radius !== undefined) params.set('radius', String(query.radius))
    const result = await this.call<{ objects: JsonObject[] }>('GET', `/ego/query?${params}`, undefined, signal)
    return result.objects
  }

  observe(signal?: AbortSignal): Promise<JsonObject> {
    return this.call('POST', '/ego/observe', {}, signal)
  }

  motionStatus(signal?: AbortSignal): Promise<JsonObject> {
    return this.call('GET', '/ego/motion', undefined, signal)
  }

  async captureCameras(signal?: AbortSignal): Promise<JsonObject> {
    const packet = await this.call<unknown>('POST', '/ego/cameras/capture', {}, signal)
    return saveCameraCapture(packet, this.config.cameraCaptureDir, this.config.cameraMaxBytes, signal)
  }


  async cameraCalibration(signal?: AbortSignal): Promise<JsonObject> {
    return parseCameraCalibration(await this.call<unknown>('GET', '/ego/cameras/calibration', undefined, signal), this.profile)
  }


  startRgbRecording(fps: number, maxFrames: number, requestKey: string, signal?: AbortSignal): Promise<JsonObject> {
    return this.call('POST', '/ego/rgb/record/start', { fps, max_frames: maxFrames, request_key: requestKey }, signal)
  }


  rgbRecordingStatus(id: RecordingId, signal?: AbortSignal): Promise<JsonObject> {
    return this.call('GET', `/ego/rgb/record/status?recording_id=${encodeURIComponent(id)}`, undefined, signal)
  }


  stopRgbRecording(id: RecordingId, cancel: boolean, signal?: AbortSignal): Promise<JsonObject> {
    return this.call('POST', '/ego/rgb/record/stop', { recording_id: id, cancel }, signal, this.config.timeoutMs + 20_000)
  }


  rgbRecordingEvidence(id: RecordingId, signal?: AbortSignal): Promise<JsonObject> {
    return this.call('POST', '/ego/rgb/record/export', { recording_id: id }, signal)
  }


  prepareNovelAnything(id: RecordingId, sourceCount: number | undefined, signal?: AbortSignal): Promise<JsonObject> {
    return this.call('POST', '/ego/rgb/prepare-novelanything', { recording_id: id, num_source_views: sourceCount }, signal)
  }


  async gripperPose(signal?: AbortSignal, arm?: 'left' | 'right'): Promise<JsonObject> {
    const path = arm === undefined ? '/ego/gripper/pose' : '/ego/gripper/pose?arm=' + encodeURIComponent(arm)
    return parseGripperPose(await this.call<unknown>('GET', path, undefined, signal))
  }


  explore(signal?: AbortSignal, timeoutS = this.profile === 'toy' ? 120 : undefined): Promise<SkillJob> {
    if (this.config.readOnly) throw new EgoError('This protection review only permits observation')
    return this.call('POST', '/ego/explore', {
      owner: this.config.owner, intentRevision: this.config.intentRevision, taskId: this.config.taskId,
      ...(timeoutS === undefined ? {} : { timeoutS }),
    }, signal)
  }

  predict(skill: EgoSkill, params: JsonObject, signal?: AbortSignal): Promise<PredictionReceipt> {
    return this.call('POST', '/ego/predict', { skill, params, intentRevision: this.config.intentRevision,
      ...(this.config.skillSessionId ? { sessionId: this.config.skillSessionId, taskId: this.config.taskId } : {}) }, signal)
  }

  receipt(id: string, signal?: AbortSignal): Promise<PredictionReceipt> {
    return this.call('GET', `/ego/receipt?id=${encodeURIComponent(id)}`, undefined, signal)
  }

  inspect(entity: string, px: number, signal?: AbortSignal): Promise<InspectResult> {
    return this.call('POST', '/ego/inspect', { entity, px }, signal)
  }

  screwHoles(entity: string, signal?: AbortSignal): Promise<JsonObject> {
    return this.call('POST', '/ego/screw-holes', { entity }, signal)
  }

  matchFace(entities: string[], reference: string, px: number, signal?: AbortSignal): Promise<FaceMatchResult> {
    return this.call('POST', '/ego/match-face', { entities, reference, px }, signal)
  }

  annotate(annotation: Annotation, signal?: AbortSignal): Promise<JsonObject> {
    return this.call('POST', '/ego/annotate', annotation, signal)
  }

  forget(forgetting: Forgetting, signal?: AbortSignal): Promise<JsonObject> {
    return this.call('POST', '/ego/forget', forgetting, signal)
  }

  async candidates(query: CandidateQuery, signal?: AbortSignal): Promise<Candidate[]> {
    return (await this.call<{ candidates: Candidate[] }>('POST', '/ego/candidates', query, signal)).candidates
  }

  reflect(failure: FailureReport, signal?: AbortSignal): Promise<Reflection> {
    return this.call('POST', '/ego/reflect', failure, signal)
  }

  async run(receiptId: string, signal?: AbortSignal, notifyCompletion = false): Promise<SkillJob> {
    if (this.config.readOnly) throw new EgoError('This protection review only permits observation')
    try {
      return await this.call('POST', '/skill/run', {
        receipt: receiptId, owner: this.config.owner, intentRevision: this.config.intentRevision,
        taskId: this.config.taskId, notifyCompletion: notifyCompletion || undefined,
      }, signal)
    } catch (error) {
      if (signal?.aborted || !(error instanceof EgoError) ||
        (error.status !== undefined && error.status < 500)) throw error
      // POST may have reached the robot even when its response did not reach us.
      const path = `/skill/status?receipt=${encodeURIComponent(receiptId)}`
      const job = await this.call<Partial<SkillJob>>('GET', path, undefined, signal).catch(() => undefined)
      if (job?.id) return job as SkillJob
      const hold = await this.stop(signal).catch(() => undefined)
      const state = hold ? 'motion hold requested' : 'motion hold could not be confirmed'
      throw new EgoError(`dispatch result for ${receiptId} is unknown (${state}); inspect the robot before resuming`)
    }
  }

  get policyEnabled(): boolean {
    return Boolean(this.config.skillSessionId && this.config.taskId && this.bodyCapabilities?.configuredSkills?.some(i => i.type === 'Policy'))
  }

  policyRun(segmentId: string, instruction: string, implementationId: string, signal?: AbortSignal): Promise<JsonObject> {
    if (!this.policyEnabled || this.config.readOnly) throw new EgoError('Policy motion is unavailable in this turn')
    return this.call('POST', '/ego/policy/run', {
      sessionId: this.config.skillSessionId, taskId: this.config.taskId, owner: this.config.owner,
      intentRevision: this.config.intentRevision, segmentId, instruction, implementationId,
    }, signal)
  }

  policyStatus(jobId: string, signal?: AbortSignal): Promise<JsonObject> {
    const { skillSessionId, taskId } = this.config
    if (!skillSessionId || !taskId) throw new EgoError('No active policy task')
    const query = new URLSearchParams({ job: jobId, sessionId: skillSessionId, taskId })
    return this.call('GET', `/ego/policy/status?${query}`, undefined, signal)
  }

  job(jobId: string, signal?: AbortSignal): Promise<SkillJob> {
    return this.call('GET', `/skill/status?job=${encodeURIComponent(jobId)}`, undefined, signal)
  }

  verifyPlacement(jobId: string, goal: JsonObject, signal?: AbortSignal): Promise<JsonObject> {
    return this.call('POST', '/ego/verify-placement', {
      job: jobId, goal, owner: this.config.owner, intentRevision: this.config.intentRevision,
    }, signal)
  }

  wait(jobId: string, timeoutS: number, signal?: AbortSignal): Promise<SkillJob> {
    return this.call('POST', '/skill/wait', { job: jobId, timeoutS }, signal, timeoutS * 1000 + this.config.timeoutMs)
  }

  stop(signal?: AbortSignal): Promise<JsonObject> {
    if (this.config.readOnly) throw new EgoError('This protection review only permits observation')
    return this.call('POST', '/skill/stop', {
      owner: this.config.owner, intentRevision: this.config.intentRevision,
    }, signal)
  }

  directBody(command: DirectBodyCommand, signal?: AbortSignal): Promise<JsonObject> {
    if (this.config.readOnly) throw new EgoError('This protection review only permits observation')
    const timeoutMs = this.config.timeoutMs + ('rabActions' in command ? 250 * command.rabActions.actions.length : 0)
    return this.call('POST', '/ego/body/command', {
      ...command, owner: this.config.owner, intentRevision: this.config.intentRevision,
      taskId: this.config.taskId,
    }, signal, timeoutMs)
  }

  reportProblem(report: ProblemReport, signal?: AbortSignal): Promise<JsonObject> {
    return this.call('POST', '/ego/alert', { ...report, source: 'agent', level: 'blocked' }, signal)
  }
}

export default EgoRuntimeClient
