# Aurelia execution roadmap

This document turns the [Unified Master Blueprint](aurelia-unified-master-blueprint.md) into testable delivery gates. It reconciles the Windows roadmap proposed in pull request #4 with the product, focus, gaze, panel and migration design merged in pull request #5. Current contract and migration evidence is linked below; an open pull request is candidate evidence, not an accepted baseline.

The documents have different jobs:

- The master blueprint owns product boundaries, architecture, trust rules and the conceptual subsystem phases.
- This roadmap owns the current evidence, dependency order and acceptance gates for work that is promoted toward a release.
- The [short unified roadmap](unified-roadmap.md) is an overview. If it conflicts with either detailed document, the master blueprint governs safety and architecture, and this roadmap governs release evidence.

Gate numbers are not the same as the blueprint's phase numbers. A blueprint phase describes what is built; a gate describes what must be proven before the result advances.

## Product boundary

- **Aurelia** owns perception, the HUD, voice, personal memory, approval UI, local action broker, elevated helper and local audit log.
- **Consilium** deliberates, routes specialists and returns proposals or structured results. It never grants approval or dispatches an Aurelia action.
- **Independent providers** keep their own apps, data, releases, recovery and standalone operation. Adapters expose scoped capabilities and return receipts.
- Screen text, files, provider output and council output are untrusted context. Only an Aurelia approval that is valid for the exact operation can authorize dispatch.
- The Aurelia core lives in this public repository by the owner's decision. Never commit credentials, personal data, private migration material, machine-specific paths or proprietary Forge research.

## Evidence snapshot

This table distinguishes repository state from live or branch-only evidence. A live demonstration does not imply that its implementation is on `main` or released.

| Capability | Current evidence | Remaining gate |
|---|---|---|
| Reticle, UI Automation hover, OCR fallback, appointment cards and tray Enable/Pause | [PR #6](https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/pull/6) at `8c290c6`; Windows Notepad candidate demonstrated under #879 | Review and merge the candidate, then repeat installed-build acceptance |
| Automatic Calendar, Map and Contact windows beside the source app | Same PR #6 candidate; live Windows acceptance confirmed automatic side windows, preserved Notepad focus and Pause closing all three | Add automated wrong-window and Notepad same-window/different-tab tests; repeat against an installed build |
| Wire Bus proposal, approval and structured-result fixtures | Wire Bus v1 merged in [PR #7](https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/pull/7) at `a550a63`; canonical digest contract is [PR #14](https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/pull/14) at `cf30793` | Merge the digest contract, implement the authenticated local bridge and prove runtime enforcement end to end |
| Consilium coordination | Task and provider routing exists in Consilium. For storyline scenes Consilium is a display-only provider on the scene bus: it sends scenes and is told what the person chose, and can approve or run nothing through it | Prove an authenticated, scoped Aurelia round trip without making Consilium an execution authority |
| Standalone JARVIS | Audit and parity ledger merged in [PR #10](https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/pull/10) at `ca4089c`; read-only migration candidate is [PR #12](https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/pull/12) and transactional Apply/Verify/Rollback candidate is [PR #13](https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/pull/13) at `9950061` | Windows review, representative-data Apply/Verify/Rollback, fresh JARVIS launch and a signed recovery baseline |
| Palamedes provider and Tool Center | Least-privilege Palamedes provider merged to its `main` at `368ac21`; Tool Center evidence contracts merged in [PR #11](https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/pull/11) at `48a1712` | Publish a signed provider release and pass installed launch, outage and rollback acceptance before marking it compatible |
| Storyline scenes: linked windows, leader lines and told-in-order briefings | Candidate branch `claude/festive-noether-7aonnp`: the [Scene v1 contract](../wire/scene/v1/README.md), the local scene bus and the [Python renderer](../aurelia/spatial/README.md). Schema fixtures and 83 Python tests pass, including a provider, the bus and the HUD over a real local socket; drawn without a display on Linux only. Consilium's thin client (its branch of the same name) was run against this bus and HUD from the app's Windows origin: scene out, pointer both ways, a choice back | Review and merge; Windows desktop acceptance (click-through, always-on-top, focus, mixed scaling); run the spoken path; join the anchor to the reticle's lock-on; the round trip inside the installed Consilium app with an AI writing the scene |
| The assistant: a reticle in place of the pointer, live storyboard, conversation, approved computer control | Candidate branch `claude/beautiful-brahmagupta-p50yv6`: [`aurelia/hud`](../aurelia/hud/README.md). Its Python tests pass on Linux, and it was run on a Linux X11 desktop with a real editor ([picture](../media/assistant-storyboard.png)): snapping, a contradiction found between two documents with no model, and look, click, type and prove with approvals, driven by a scripted stand-in for the model | A real local and remote model; Windows acceptance of UI Automation, OCR, pointer, hotkeys and input; figures on a GTX 1060; a real microphone; a reader for the hand-off folder in Consilium |
| Voice, personal memory and proactive briefings | Storyline briefings (above) speak only about a storyline a provider sent, honour mute, snooze and quiet hours, and name their source. The assistant (above) adds spoken briefings and notes to remember; briefings from calendars and other named sources remain planned | Implement only after the narrow HUD and action gates pass |
| Mouse focus, panel pool and layered analysis | Designed in the master blueprint | Implement and measure before adding gaze as an input |
| Gaze and cross-machine handoff | Designed; no implementation evidence | Single-camera local gate, then multi-camera and cross-machine gates |

Update this snapshot only with a commit, build, test, live receipt or other reproducible evidence. Link the evidence and state whether it came from `main`, a candidate branch or an installed release.

## Adapter baseline

The detailed contract is in [Section 8 of the master blueprint](aurelia-unified-master-blueprint.md#8-wire-bus-and-tool-contract). Every enabled adapter must also satisfy these delivery rules:

- Its manifest names the owner, contract versions, capabilities, schemas, data scopes, approval rule, offline behaviour, health source and resource budget.
- Messages support discovery, health, context grants, typed requests, progress, results with receipts and cancellation. Requests have action and correlation IDs.
- Every observation is bound to a session generation, source window and document or tab, observation time and expiry. Focus, tab, permission or provider changes invalidate stale work.
- Approval is bound to the operation, parameters, target, scope, observation and expiry, all rechecked against the exact bytes immediately before dispatch.
- Retries deduplicate by action ID. If dispatch may already have happened, reconcile the outcome before retrying.
- Logs and receipts are local and redacted. Provider health and link health are reported separately.

## First provider map

This is a delivery queue, not permission to integrate or publish private data.

| Provider | First scoped capability | Entry condition |
|---|---|---|
| Consilium | Read task status, then return one structured proposal | Accepted Wire Bus contract and runtime context-grant enforcement |
| Palamedes | `project.status.read`: installed version, health source and observation time | Merged least-privilege provider plus a signed release, verified Windows install and owner-confirmed health source |
| Optimus | Published, installed and shortcut-target versions reported separately | Install and verify the current release |
| Daedalus | Last successful engineering run with commit and time | Confirm authoritative build/test status |
| Angerona | Release and installed status | Published release and stable health source |
| Angerona Mini Scanner | Installed version, then redacted scan summaries | Authoritative version and result source |
| Athena / practice range | Harness and acceptance evidence | Hardware and Unity acceptance complete |
| Strata | Provider availability and supported material formats | Compatible GPU or a verified fallback path |
| Glass | Read-only playback and asset status | Owner and device interface confirmed |
| AnonRouter | Version and availability only | Owner and runtime confirmed; no keys or personal data without approval |
| Local JARVIS | Read-only inventory through a temporary bridge | Verified backup and inventory baseline |

Palamedes remains the first low-risk provider pilot. Consilium task routing is exercised before the pilot, but a receipt must come from Palamedes itself for the provider gate to pass.

## Delivery gates

### G0 — Narrow typed Guide

The user selects a window and types a question. A scripted provider returns one guidance step. The HUD shows a DPI-aware highlight or card without taking focus. This reuses the appointment HUD but sends no pixels to a model.

**Pass when:** the target is correct at 100%, 150% and 200% scaling and on mixed-DPI monitors; focus remains in the target app; tab and app changes clear stale UI; explicit dismissal prevents reopening; older-session replies are discarded; provider loss shows an offline state; and repeated installed-build runs produce zero wrong-target highlights. Record start/stop time, time to first useful highlight, CPU and RAM.

### G1 — Mouse lock and instant panel

Implement the blueprint's focus pointer, sticky mouse lock, panel pool and tiered fill before gaze. Tier 0 uses only cached target metadata; deeper tiers may stream after the lock.

**Pass when:** the panel first paints within one display frame on the reference machine; pin, follow, dismiss and edge placement work; nearby targets do not cause flicker; stale tier updates cannot overwrite a newer target; and resource use stays inside the documented budget.

### G2 — One read-only provider

After a routing fixture, Aurelia requests Palamedes status through the scoped adapter and presents the result with the same correlation ID.

**Pass when:** the version and health source match the verified installation; denied scope and unknown capability requests are refused; stale data, unsupported contract versions, Palamedes outage and Consilium outage are simulated separately; and Aurelia plus standalone Palamedes keep working throughout.

### G3 — Selective pixel capture

Use Windows Graphics Capture only for the chosen window, only when accessibility and local OCR are insufficient, and only with consent and a visible indicator. Frames remain in memory; old frames are dropped; changed regions are processed.

**Pass when:** other-window capture is refused; the indicator is present for the entire capture; Procmon finds no frame writes; and Pause or consent withdrawal stops capture immediately.

### G4 — Gaze input, then handoff

Add gaze only after G1 is stable. First prove one local camera with calibration and hold-to-engage. Then add per-camera workers, arbitration, shared screen coordinates and an authenticated sensor agent on the second machine.

**Pass locally when:** large-target look-to-lock works on one monitor, mouse movement takes over immediately, gaze resumes predictably, calibration can be reset, frames remain local and looking alone never activates an action. **Pass handoff when:** monitor and machine transitions meet the recorded latency target without losing the lock, a missing camera or peer degrades safely, and no raw gaze or camera frames cross the Wire Bus.

### G5 — Voice and steering

Add opt-in push-to-talk with typed fallback. Keep conversation separate from execution.

**Pass when:** the mic is open only while requested; typed input works with mic access denied; Stop and physical takeover cancel pending work; late replies are ignored; corrections replace rather than append the active step; and resume requires a fresh observation and approval. Measure input-to-cancel latency.

### G6 — One approved reversible action

Run one fake-calendar action through the Aurelia broker. Prefer a provider adapter, then an accessibility control pattern, then synthetic input. Consequential effects receive exact review.

**Pass when:** the action runs once, its outcome is verified and undo works; denial, expiry, replay, changed arguments, changed context bytes, stale observation, revoked permission and focus loss all stop dispatch; a lost response reconciles without duplication; wrong-window actions remain zero; and the audit record is redacted. Elevated operations use a separate allow-listed helper and still retain review gates.

### G7 — Memory and proactive briefings

Add visible project-scoped memory, then opt-in briefings from named sources.

**Pass memory when:** create, inspect, edit, export and delete work; source, scope and expiry are visible; and deleted data is never recalled. **Pass briefings when:** a synthetic event produces one sourced, timestamped briefing; quiet hours, snooze, mute and consent withdrawal work; stale and duplicate events are suppressed; source outages degrade visibly; and no briefing authorizes an action.

### G8 — Cross-project workflow and Tool Center

Consilium may propose a multi-provider plan. Aurelia displays the exact steps and executes approved ones through scoped adapters. Tool Center reports compatibility, permissions, health, install state and rollback without making apps depend on Aurelia.

**Pass when:** optional offline steps are skipped and reported; required offline steps pause and resume without repeating completed work; cancel and restart work; independent apps still work during Aurelia and Consilium outages; signed installer, compatibility and rollback checks pass; and every step has a correlated receipt.

### G9 — JARVIS migration and cutover

Use a temporary read-only bridge, then migrate one verified feature at a time.

**Pass each feature when:** behaviour and settings meet the parity test; data counts and hashes reconcile; restore and rollback drills pass; and the standalone feature still works until cutover. **Pass cutover only when:** full scoped parity, data reconciliation, security, performance and user approval are complete; fresh-sign-in workflows pass; the old launcher and services are retired reversibly; and the original source, history and recovery archive remain intact.

## Release evidence

A gate report records:

1. exact commit and build or installer hash;
2. hardware, OS, display scaling and provider versions;
3. commands, fixtures and manual steps;
4. measured distributions, not only averages;
5. failures and unresolved risks;
6. screenshots or receipts with personal data redacted;
7. rollback result; and
8. whether the evidence came from `main`, a candidate branch or an installed release.

Performance figures remain proposals until the Windows baseline is recorded. A gate is not complete because its code exists; it is complete only when its acceptance evidence is reproducible.

## Open decision

- The repository has no license. Until the owner chooses one, all rights are reserved.
