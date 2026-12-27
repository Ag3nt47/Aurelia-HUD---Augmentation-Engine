# Aurelia Windows roadmap v2.1

Reviewed by the council; tracked as #1752.

## 1. Product shape
- **Aurelia**: the one Windows assistant and the successor to local JARVIS. It owns perception, the HUD, voice, the approval UI, the local action broker, the elevated helper and the local audit log.
- **Council (Consilium)**: planning, specialist routing, task status and cross-project coordination. It can only propose.
- **Projects**: each keeps its own app, data, releases and operations. Adapters expose scoped capabilities and return receipts.
- **Rule:** screen text, file text and Council output are context or proposals. Only the user's approval in Aurelia authorizes an action.
- **Code home:** this repository (public). Never commit secrets, personal data or machine-specific paths.

## 2. What exists today
| Capability | State | Evidence |
|---|---|---|
| Reticle, UI Automation hover, local OCR fallback, appointment cards, tray Enable/Pause | Done | #879, live Notepad check |
| Cards open beside Notepad automatically; close on focus loss, reopen on the same tab | In progress | #1579 |
| Wire Bus proposal and approval contract | Test fixtures only | #880, 29 tests; no native bridge or HUD UI yet |
| Wire Bus v1 contracts | Awaiting council acceptance | #878 |
| Control of enrolled computers | In Consilium | paired worker protocol |
| Standalone JARVIS | Running, not inventoried | #882 |
| Voice, window capture, actions, memory, briefings | Not started | - |

## 3. Shared adapter contract (extends Wire Bus v1)
- **Manifest:** id, owner, supported contract versions, capabilities (read, propose or act) with schemas, data scopes, approval rule per capability, offline behaviour, health source. An adapter is enabled only once its owner is confirmed.
- **Messages:** discover, health, context.grant (names the data and destination, expires), request (typed, with action ID and correlation ID), progress, result plus receipt, cancel.
- **Freshness:** each observation is tied to a session generation, the window and document/tab (or project resource), and an expiry. A change of focus, tab, permission or provider cancels pending proposals. Results carry the adapter's observation time; cached results show their age. App health and link health are reported separately.
- **Actions:** approval is bound to the exact operation, parameters, target, scope and expiry, all re-checked just before dispatch. Retries are deduplicated by action ID. If an action may already have been dispatched, its outcome is checked before any retry. Receipts are redacted and stored locally.

## 4. Project integration map
| Project | Evidence | First adapter | Blocker |
|---|---|---|---|
| Consilium Council | Task board, coordination | Read task status (routing test before M1) | none |
| **Palamedes** (M1 pilot) | Browser tests and desktop release builds passed at 47a2fd7 | `project.status.read`: installed version, health, source, observation time | Verify the Windows install; agree a health source with its owner |
| Optimus | 0.12.65 published; local shortcut launches 0.12.58 | Published, installed and shortcut-target versions reported separately | Install and verify 0.12.65 |
| Daedalus | Scheduled security runs passed at d96acd6 | Last successful run with commit and time | Build and test status unverified |
| Angerona | Separate delivery | Release and installed status | No published release yet |
| Angerona Mini Scanner | Staged | Installed version once verified; scan summaries later | The exe has no version info; needs an authoritative status source |
| Athena / practice range | Hardware and range acceptance open | Harness and acceptance evidence | Hardware acceptance, Unity license |
| Strata | Generative materials | Provider availability and formats | Needs 4 GB of video memory; the test GPU has 3 GB |
| Glass | Aerial playback on a TV | Read-only playback and asset status | Owner and device interface to confirm |
| AnonRouter | Installed for Python 3.12 and 3.14 | Version and availability | Owner and runtime to confirm |
| Local JARVIS | Requirements recorded (#659, Desktop button, enrolled computers) | Read-only inventory through a bridge | #882 inventory and backup |

## 5. Milestones
Performance targets are proposals until #881 records the Windows baseline on the Windows test PC.

### M0: Typed Guide fixture (in parallel: JARVIS inventory and backup baseline)
The user picks a window and types a question; a scripted provider returns a step; once submitted, the HUD shows a DPI-aware highlight or step card without taking focus. Reuses the #879 HUD and the #1579 target checks. No pixel capture.
**Acceptance:** correct target at 100, 150 and 200% scaling and on mixed-DPI monitors; focus stays in the target app; a tab change in the same window clears the card (proposed target 500 ms); switching apps and back behaves correctly; explicit dismissal stops reopening; a late reply from an older session is discarded; provider loss shows a typed offline message with no stale card; 0 wrong-target highlights. Repeated in installed Notepad. Measured: start/stop time, time to first useful highlight, CPU and RAM.

### M1: One scoped integration (Palamedes, read-only)
Routing test on the Consilium task board first. Then Aurelia asks for Palamedes status through the Council and the result with the same correlation ID returns to the HUD. Depends on #878 acceptance, the #880 native bridge and a verified Palamedes install.
**Acceptance:** reported version matches the install; a denied scope and an unregistered capability are refused; stale data, an unsupported contract version, a Palamedes outage and a Council outage are each simulated separately; the Guide and standalone Palamedes keep working throughout.

### M2: Selective pixel capture
Windows Graphics Capture only on the chosen window, only when UI Automation and the existing local OCR are not enough, and only with consent and a visible indicator. Frames stay in memory, old frames are dropped, only changed regions are processed.
**Acceptance:** capture of any other window is refused; the indicator is visible whenever capture runs; no frames are written to disk (Procmon); capture stops on Pause and when consent is withdrawn.

### M3: Voice and steering
Opt-in push-to-talk, typed fallback, conversation separated from execution.
**Acceptance:** the mic is open only while push-to-talk is active; typed input works with mic permission denied; Stop and physical takeover cancel pending work immediately; nothing new is dispatched after cancellation; a late provider reply is ignored; corrections replace the current step; resuming needs explicit approval and starts from a fresh observation. Input-to-cancel time is measured on the Windows test PC.

### M4: One approved action
One supervised action at a time through the #880 broker. Preference: project adapter, then UI Automation control pattern, then synthetic input. Consequential actions get an exact review. Fixture: a reversible action on the fake calendar.
**Acceptance:** runs once and the result is verified; undo works; denial, expiry, replayed approval, changed arguments, stale observation, revoked permission and focus loss before dispatch are all rejected; a response lost after dispatch is reconciled without a duplicate effect; 0 wrong-window actions; the audit log redacts secrets.
**#659:** an unelevated HUD cannot send input to elevated windows, so admin operations go through a separate elevated helper with an allowlist of typed operations, set up once with UAC. Verify it after a fresh sign-in, and that consequential operations still need review.

### M5: Contextual memory
Visible memory, scoped by project, with source and expiry.
**Acceptance:** create, inspect, edit, export and delete work; scope and expiry are respected; deleted entries are never recalled.

### M6: Proactive briefings
Only from sources the user enables.
**Acceptance:** a synthetic event produces one briefing with source and time; quiet hours, snooze, mute and withdrawn consent are respected; stale and duplicate events and source outages are handled; no briefing leads to an action without fresh approval.

### M7: Cross-project workflows and Tool Center (#883, #884)
The Council proposes a plan, the user approves it, Aurelia executes it step by step.
**Acceptance:** an optional offline step is skipped and reported; a required offline step pauses with a receipt and resumes without repeating finished actions; cancel and restart work; each app works standalone; version compatibility, installer verification and rollback for independent releases pass.

### M8: JARVIS migration and cutover (#882)
Temporary bridge, then one feature at a time.
**Per feature:** parity test, record counts and hashes, restore drill, rollback. **Cutover:** only after full parity, data reconciliation and user approval. After a fresh sign-in, verify the Windows Desktop button, enrolled-computer control and admin workflows. Retire the launcher and services; keep the original source and recovery archive; confirm rollback can restore them.

## 6. Model providers
Scripted (fixtures), local llama.cpp, or an API vision model; no hard dependency on any one. Skydive is a ChatGPT Mac feature, not an API, so it is only a reference for how guidance, correction, takeover and Stop should feel. Aurelia's targets come from its own measurements.

## 7. Open decisions
- A license for this repository (currently all rights reserved). Decide after M1.