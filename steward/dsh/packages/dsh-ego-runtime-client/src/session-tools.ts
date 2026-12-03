import type { Context } from '@deepseek-ai/cordis'
import type {} from '@deepseek-ai/dsh-agent'
import type {} from '@deepseek-ai/dsh-tools'
import { egoTaskGroups } from '@steward/dsh-ego'

function skillChoices(properties: unknown): string[] | null {
  if (!properties || typeof properties !== 'object' || !('skill' in properties)) return []
  const skill = properties.skill
  if (!skill || typeof skill !== 'object') return []
  if ('enum' in skill && Array.isArray(skill.enum)) {
    return skill.enum.filter((value): value is string => typeof value === 'string').sort()
  }
  return 'type' in skill && skill.type === 'string' ? null : []
}

/**
 * Publish an operator summary of the current agent's registered tool schemas.
 * @param ctx - the Ego client's plugin context.
 * @param readOnly - whether the launch is a protection review.
 * @param turnId - the identifier assigned by Console to this Harness process.
 */
export function reportSessionTools(ctx: Context, readOnly: boolean, turnId?: string): void {
  ctx.inject(['tools'], (ctx) => {
    const lastBySession = new Map<string, string>()
    ctx.on('agent/request', async ({ agent, signal }, next) => {
      const request = await next()
      if (signal.aborted) return request
      const schemas = ctx.tools.schemas(agent)
      const prediction = schemas.find((tool) => tool.name === 'ego_predict')
      const tools = schemas.map(tool => tool.name).sort()
      const groups = Object.fromEntries(tools.flatMap(name => {
        const definition = ctx.tools.get(name, agent)
        const group = definition && egoTaskGroups.get(definition)
        return group ? [[name, group]] : []
      }))
      const line = JSON.stringify({
        type: 'steward_tool_catalog',
        sessionId: agent.id,
        tools,
        groups,
        invocation: tools.includes('run_code') ? 'ptc' : 'native',
        turnId,
        predictSkills: skillChoices(prediction?.parameters.properties),
        readOnly,
      })
      if (lastBySession.get(agent.id) !== line) {
        lastBySession.set(agent.id, line)
        process.stdout.write(line + '\n')
      }
      return request
    })
    ctx.on('agent/disposed', ({ agent }) => { lastBySession.delete(agent.id) })
  })
}
