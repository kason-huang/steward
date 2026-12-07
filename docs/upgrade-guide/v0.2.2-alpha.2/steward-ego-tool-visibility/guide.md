---
kind: upgrade-guide
description: "Steward robot sessions remove unavailable motion tools and require a compatible simulation clock for G1 policy execution."
---

# Steward filters robot tools by the current session

English | [中文](guide.zh.md)

## Change

Earlier Ego Harness profiles could advertise motion tools during protection review and fall back to the mode's default skills when the body reported no compatible prediction skills. Protection review now omits motion bindings. A compatible capability list determines the available prediction enum, and an empty intersection leaves any supported job-status tool available on its own. The G1 policy stream requires the world to report compatibility with its 50 ms control period.

Robot chat clients previously selected an execution mode and an optional policy. A new robot session now selects a skill preset and an orchestration rule. A preset explicitly lists each implementation, version, and visibility. An empty list exposes zero S1 skills.

## Migration

1. In saved programs, check for `tools.skill_run`, `tools.ego_explore`, and any required S0 bindings before issuing motion. Use available observation and job-status tools in protection review.
2. If `tools.ego_predict` is available, select a skill from its current SDK declaration. If the program needs a missing prediction or motion binding, report the missing capability.
3. For `body_execute_rab_actions`, update the simulation and Ego Runtime with the Harness. Launch G1 with `steward up --freeze-idle` and use a physics step that divides 50 ms. Confirm the tool appears under **S0 直控** after the session reports its tools. The next request still requires current observation identifiers.
4. In robot clients that send `mode` or `policyId` to `POST /console/chat/reset`, replace those fields with `skillConfigId` and `orchestrationRuleId`. Read the choices from `agents.robot.skillConfigs` and `agents.robot.orchestrationRules` in `GET /console/chat`. In Console, preview the selected skills under **S1 技能与工具**, then click **新会话** to apply them.
5. When calling `policy_run` from a saved program, pass the selected `implementationId` from this turn’s tool declaration along with the segment ID and instruction. Confirm the implementation and version in the job record.
