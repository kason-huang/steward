---
kind: upgrade-guide
description: The original Steward guest-visit scene changes its default G1 spawn from the kitchen to the coffee table.
---

# Steward guest-visit spawn

English | [中文](guide.zh.md)

## Change

In `phase0-rab-host-guests-original`, G1 starts east of the coffee table at `(-1.95, 0.98, 0)` m and faces west. Previously it started at the recorded kitchen pose.

## Migration

1. Load `phase0-rab-host-guests-original` again after updating Steward. Existing scenes that still use the recorded kitchen spawn adopt the new default on load. Customized spawn poses are preserved.
2. Confirm the G1 starts facing the coffee table and returns there when the episode resets.
