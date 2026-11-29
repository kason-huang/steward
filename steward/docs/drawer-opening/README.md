# Kitchen drawer opening and observation

English | [中文](README.zh.md)

## Scenario

In `phase0-kitchen`, the mobile robot approaches the closed drawer of the freestanding cabinet, pulls it open, and observes the contents. The robot starts empty-handed and needs a recent observation of the selected drawer. The required result is a confirmed minimum opening and a report of any visible contents. Missing content evidence leaves the contents unknown.

The [open and observe program](../../dsh/recipes/open-drawer-and-observe.mjs) uses the current drawer's Ego ID and accepts the required opening, observation age, and job wait limit as arguments. The robot verifies the result from Ego observations. In a simulation trial, the cabinet's drawer joint provides an independent check.

## Observed results

| Body and perception | Result |
|---|---|
| `steward-bot`, Phase 0 | The `open` job succeeded. Ego estimated a 32.7 cm opening and the simulated drawer joint measured 29.2 cm. The program reported the contents as unconfirmed. |
| `xlerobot`, Phase 1 | The program confirmed the opening in the original kitchen. The MuJoCo slide measured 30.2 cm and Ego estimated 39.2 cm. Contents were unconfirmed. |
| `xlerobot`, Phase 0, translated and rotated room, taller cabinet | The program opened the same handle design by 30.8 cm. A separate `close` returned the slide to within 1.5 mm of its closed position. |

The arm uses its native inverse kinematics to approach with a tilted jaw. The simulator confirms a grasp after both fingers load the same handle. Contact and friction drive the drawer. The skill monitors the signed slide travel, stops the base if contact is lost, and reports success only after sufficient travel.

The approach uses the estimated handle position, the observed or inferred drawer front, and the measured dock pose. Phase 0 includes the signed opening direction in an ideal drawer detection. Phase 1 estimates the front from RGB-D furniture geometry. The local search covers a finite range in reach and height. After releasing the handle, the robot stops at the checked viewing pose and the program takes a fresh observation there. A miss or loss of contact requires a fresh observation before planning another attempt.

## Reuse in another scene or body

- Identify the target drawer from the current scene and verify its handle, pull direction and required opening. Discover the body's supported actions and available cameras through `ego_capabilities`.
- Check clearance along the final approach with the arm in its actual driving posture. Check the handle approach at the required reach, lift and pitch together. Verify that both jaws can load the handle and have room to open and withdraw. On a simulated drawer, declare the handle on the prismatic link and keep its contact geometry furthest along the opening axis.
- Use the same sequence of observing, predicting, executing a feasible receipt within the risk limit, and observing the result. Keep scene coordinates and arm limits in their owning data. The recorded values above describe one kitchen setup.
- Record the failed stage, the starting arm posture and the last observation. If the job stalls, observe the current state before planning again. If motion protection activates, the operator confirms standstill and decides whether to resume.
