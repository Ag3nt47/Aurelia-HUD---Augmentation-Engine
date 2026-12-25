# Aurelia — Unified Master Blueprint

*One intelligence. Every application. Every device.*

Version 2.0 | 15 December 2026 | Status: pre-alpha, design stage

This is the single reference document for Aurelia. It merges three earlier documents and adds the focus, eye-tracking and instant-analysis design agreed on 15 December 2026:

| Source | What it contributed |
|---|---|
| Aurelia HUD — Master Blueprint | Core HUD, reticle, scenarios, Wire Bus, layers, visual rules (Parts II and IV) |
| Aurelia HUD — Expanded Master Blueprint (13 Dec 2026) | Strategy, feasibility corrections, research pillars, trust controls, benchmark, roadmap (Parts I, IV, V, VI) |
| Unified Ecosystem Consolidation Plan v1.0 (13 Dec 2026) | Ecosystem boundaries, repository decisions, tool contract, migration stages, council charter (Parts I and VI) |
| Design session, 15 Dec 2026 | Unified focus pointer, eye tracking, multi-camera handoff, lock-on engine, instant analysis panels, coordination view (Part III) |

**Nothing in this document has shipped.** Every capability is planned. Every number is a proposed target, not a measurement. The concept video in this repository is a scripted mockup.

The [Aurelia execution roadmap](aurelia-execution-roadmap.md) records current candidate evidence and the acceptance gates used to promote implementations. This blueprint owns architecture and safety; the execution roadmap owns release evidence.

**Where sources disagreed, this document applies these rules:**

- The corrected engineering requirements (Section 17) replace the original blueprint's real-time scheduling, CPU pinning, memory locking and "zero latency" language.
- Windows 10/11 is the primary platform. macOS follows after the Windows core is stable.
- The project name is Aurelia. Earlier "Netrunner" names in paths and identifiers become `aurelia`.
- Consequential actions follow propose, approve, execute. The original "Execute all in one click" still exists, but shows each effect before committing.
- This document governs Aurelia features. Part VI, Sections 25 to 27, governs ecosystem boundaries. A conflict between them is settled by a recorded architecture decision before implementation.

---

## Contents

**Part I — Vision and ecosystem**
1. What Aurelia is
2. Strategic position and assessment
3. Ecosystem architecture

**Part II — The core HUD**
4. Lifecycle and auto-start
5. Reticle states
6. Scenario workflows
7. Architecture: four layers, fifteen subsystems
8. Wire Bus and tool contract
9. Visual language

**Part III — Focus, gaze and instant analysis (new)**
10. Unified focus pointer
11. Eye tracking and multi-camera handoff
12. Lock-on engine
13. Instant analysis panels
14. Coordination view
15. Game and non-accessible surfaces

**Part IV — Engineering**
16. Repository and module layout
17. Feasibility and corrected requirements
18. Privacy, safety and trust

**Part V — Research and evaluation**
19. Research pillars
20. Competitive landscape
21. Aurelia Semantic Interaction Benchmark (ASIB)

**Part VI — Delivery and governance**
22. Implementation roadmap
23. JARVIS ingestion
24. Companion capabilities, modes and autonomy
25. Repository portfolio decisions
26. Migration and release sequence
27. Council execution charter
28. Later additions
29. Commercialization and research strategy

**Appendices**
A. Open decisions
B. Change log

---

# Part I — Vision and ecosystem

## 1. What Aurelia is

Aurelia is a standalone, auto-starting desktop overlay and real-time context engine, inspired by the Iron Man HUD and the JARVIS co-pilot. It is built in Python and PySide6. It augments Windows and macOS; it does not replace either operating system.

It adds four things to the desktop:

1. **Adaptive targeting reticle.** A click-through overlay with spring-animated brackets that lock onto text, links, images and UI controls.
2. **Context and action engine.** Aurelia scans the active window for things you can act on (dates, addresses, people, links) and opens Calendar, Map and Contact modules side by side.
3. **Bidirectional Wire Bus.** A permission-scoped API that lets local models and multi-agent systems such as Consilium AI read screen context and drive the HUD.
4. **Look-to-lock focus and instant analysis (new).** The mouse and your eyes drive the same lock-on. Whatever you lock onto opens an analysis panel that is already filled in, because Aurelia analyzed it before you looked.

The reticle is a *semantic pointer*. It identifies what an object means, what actions are available, and which agent can help.

## 2. Strategic position and assessment

**Positioning:** AURELIA — The Spatial Intelligence Layer for Human–AI Computing. The mission is to turn conventional desktops into context-aware, AI-augmented environments through semantic interaction, dynamically generated interfaces and permission-controlled agent collaboration.

The central opportunity is not a cinematic HUD alone. It is a persistent interface between the human, applications, the operating system and distributed AI agents.

| Assessment dimension | Concept rating / 10 |
|---|---|
| Overall concept | 9.2 |
| Vision and ambition | 9.8 |
| Technical feasibility | 8.6 |
| Originality of integration | 9.2 |
| Commercial potential | 9.3 |
| Research potential | 9.5 |
| Ease of implementation | 4.0 |
| Portfolio and résumé value | 9.8 |

These are subjective concept ratings from a preliminary assessment. They are not validated measurements or a valuation. The individual technologies already exist; the promise is in the combination. A world-first claim, patentability or a large commercial outcome cannot be established from a blueprint.

## 3. Ecosystem architecture

Build one coherent intelligence ecosystem from multiple independently functioning applications. Aurelia is the flagship desktop assistant and primary interface. Consilium is the central reasoning and delegation engine. Other applications provide specialized capabilities. Do not merge the ecosystem into one executable, and do not force every tool to depend on Aurelia.

Conceptual flow: Human ↔ Aurelia HUD and approval broker ↔ permission-controlled Wire Bus ↔ specialized agents and OS adapters. Consilium may deliberate and propose, but only Aurelia can collect the user's approval and dispatch a local action.

### 3.1 Layers

| Layer | Responsibility |
|---|---|
| Aurelia | Voice, HUD, semantic cursor, focus and gaze, context, personal memory, user approvals, Tool Center |
| Consilium AI | Complex reasoning, council consensus, model routing, task delegation, mission coordination |
| Shared Wire Bus / tool SDK | Versioned discovery, capability contracts, authentication, events, results, health checks |
| Independent apps | Angerona, Daedalus, Optimus, Divalia, Palamedes, Cicero and other audited providers |
| Private R&D | Forge: isolated research, experiments, approved capability promotion |

### 3.2 System roles

| System | Role |
|---|---|
| Aurelia HUD | Eyes and interface: semantic perception, presentation, guidance |
| Consilium AI | Council: collective reasoning, deliberation, task routing and structured proposals; never the action authority |
| Angerona Suite | Security: link and system telemetry, risk signals |
| Daedalus AI Engineering Suite | Engineering: development and debugging workflows |
| Daedalus Forge | Private research and experimentation |
| Ollama | Local model inference |
| Wire Bus | Central nervous system: typed events, proposals, permissions |

### 3.3 Capability ownership

| Capability | Canonical owner |
|---|---|
| Assistant, voice, HUD, focus and gaze, personal memory, context | Aurelia |
| Seeing and working the desktop: screen, windows, browser and terminal control (Section 19.7) | Aurelia |
| Multi-agent reasoning and model coordination | Consilium |
| Defensive security and diagnostics | Angerona |
| AI development and engineering | Daedalus |
| Experimental algorithms and tools | Forge (private) |
| Visual components / installation | UI Design Bundle / All Projects Installer |
| IPC, logging and diagnostics conventions | Shared versioned SDK with a named maintainer |

### 3.4 Non-negotiable boundaries

- Each retained application keeps its own installation, release lifecycle, configuration, UI where appropriate, service health and recovery.
- Simple authorized actions may bypass Consilium. Complex tasks use Consilium. Neither is a single point of failure for standalone applications.
- JARVIS is the deliberate exception: ingest its reusable functionality into Aurelia, then retire the duplicate standalone product after validated parity and backup (Section 23).

---

# Part II — The core HUD

## 4. Lifecycle and auto-start

Aurelia runs as a user-session background process, so it keeps access to desktop graphics, accessibility trees and screen capture.

- **Windows:** Task Scheduler (OnLogon trigger) or a Startup registry entry, launching a watchdog-monitored process with system-tray controls.
- **macOS (later):** a user LaunchAgent (`~/Library/LaunchAgents/com.aurelia.hud.plist`, `RunAtLoad` and `KeepAlive`), preserving Accessibility and Screen Recording permissions across logins.

**Startup sequence**

1. The daemon starts silently in the tray or menu bar and brings up the local Wire Bus.
2. The transparent click-through overlay attaches across all connected monitors.
3. Auto-discovery binds local OS adapters (Accessibility, OCR, Calendar, Maps, Contacts) and pings configured peers (Consilium AI, Ollama, AngeronaSuite, companion nodes).
4. *(New)* Gaze sensors start only if gaze input is enabled, and the panel pool is pre-built (Section 13.3).

Aurelia runs at normal process priority by default. See Section 17 for the scheduling rules.

## 5. Reticle states

| State | Trigger | Behaviour |
|---|---|---|
| Roaming / idle | Focus point moving | Minimal high-contrast crosshair follows the focus point. The native cursor is preserved. |
| Target lock | 120–200 ms micro-dwell (mouse); fixation (gaze, Section 12) | Brackets spring to the element's bounds and show an entity tag: `[TXT]`, `[URL]`, `[EVT]`, `[LOC]`, `[CNT]`, `[SEC]` |
| Preview / peek | 300–500 ms dwell or modifier key | A translucent drawer slides open beside the target with a link preview, inline actions or an analysis panel (Section 13) |
| Window context scan | Hotkey, active-window trigger or agent command | Scans the visible window in one pass, brackets detected entities and opens synchronized panels |

The reticle follows the **focus point**, which may come from the mouse or from gaze (Section 10). Everything downstream behaves identically for both.

## 6. Scenario workflows

### 6.1 Hovering over body text

- **Trigger:** the focus point rests on a paragraph, log line or technical phrase in any document, browser or terminal.
- **Response:** brackets expand to the text bounds with a soft cyan fill `rgba(0, 240, 255, 0.12)`. A micro-bar appears: `[COPY]`, `[SUMMARIZE]`, `[EXPLAIN]`, `[BROADCAST TO HIVE]`. Broadcast sends the captured block to Consilium's deliberating models without manual copy and paste.

### 6.2 Hovering over a link (Link Peek)

- **Trigger:** the focus point rests on a hyperlink.
- **Response:** the reticle locks in cyan `#00F0FF` and draws a thin leader line to a floating Link Peek drawer. The drawer shows the page title, domain safety telemetry, a local-model summary and a sandboxed mini-viewport, so you can inspect the target without leaving the current window.

### 6.3 Scanning an appointment email

You open this email:

> *"Hi Luke, confirming our Thursday, Dec 17 sync at 14:30 with Marcus Vance (marcus.vance@example.com | 719-555-0194) at 415 S Sahwatch St, Colorado Springs, CO. Bring your laptop."*

Aurelia brackets the date `[EVT]`, the address `[LOC]` and the person `[CNT]` in amber `#FFB000`, directly over the email. It then opens three non-overlapping panels along the margin at once:

| Panel | Live details | Actions |
|---|---|---|
| `[CALENDAR WIRE]` | Sync w/ Marcus Vance · Thu Dec 17, 2026 · 14:30–15:30 · conflict check · *Bring laptop* | **+ Add event** (native calendar or `.ics`) |
| `[MAP WIRE]` | 415 S Sahwatch St, Colorado Springs, CO · mini map pin and route ETA | **Open route** · **Copy address** |
| `[CONTACT WIRE]` | Marcus Vance · email · phone | **+ Save contact** (OS contacts or vCard) |

**Execute all** shows each proposed effect, commits the approved ones, reports any partial failure, and folds the panels back into the reticle.

### 6.4 Look, lock, analyze (new)

- **Trigger:** you take your hand off the mouse and look at an object on any monitor.
- **Response:** the reticle moves to your gaze, snaps to the nearest target, and locks. An analysis panel opens beside it, already showing a label and basic data. Fast local analysis fills in within a few hundred milliseconds, and deeper results from Consilium stream in after that. Look at another object and the panel follows. Press the pin key and it stays.

## 7. Architecture: four layers, fifteen subsystems

### 7.1 Four core layers

```
┌──────────────────────────────────────────────────────────────┐
│ Layer 1  HUD Overlay (PySide6)                               │
│          transparent, always-on-top, click-through, multi-   │
│          monitor; input enabled only over active cards       │
├──────────────────────────────────────────────────────────────┤
│ Layer 2  Perception Engine                                   │
│          Accessibility wire: Windows UI Automation / macOS AX │
│          Vision wire: screen capture + local OCR fallback    │
│          Gaze wire (new): camera sensors + arbiter           │
├──────────────────────────────────────────────────────────────┤
│ Layer 3  Wire Bus                                            │
│          local IPC (named pipes / Unix sockets) + optional   │
│          authenticated LAN bridge, capability tokens         │
├──────────────────────────────────────────────────────────────┤
│ Layer 4  Entity & Action Router                              │
│          parsers for URLs, dates, addresses, emails, phones  │
│          + optional local LLM extraction (Ollama)            │
│          → pluggable action executors and analysis providers │
└──────────────────────────────────────────────────────────────┘
```

- **Layer 1** uses `Qt.WindowTransparentForInput` by default and enables hit-testing only over active card controls.
- **Layer 2** queries element bounds, roles, text and URLs at a point through UI Automation or AXUIElement. Where a surface is not accessible, it captures a region (`mss` / ScreenCaptureKit) and runs local OCR (PaddleOCR / Apple Vision).
- **Layer 3** connects Consilium, browsers, mail clients, AngeronaSuite and OS providers with scoped capability tokens.
- **Layer 4** combines fast deterministic parsers with structured local-model extraction and pluggable executors.

### 7.2 Fifteen planned subsystems

| Subsystem | Responsibility |
|---|---|
| CORE | Lifecycle, service registry, supervision |
| HUD | Semantic cursor, focus pointer, contextual cards and analysis panels |
| VISION | Accessibility, OCR, gaze sensing and environmental awareness |
| VOICE | Wake word, full-duplex conversation, interruption handling |
| CORTEX | Intent, reasoning and predictive assistance |
| RECALL | Encrypted local memory with user-controlled retention |
| WIRE | Typed agent event and command protocol |
| NEXUS | Authenticated cross-device coordination, including cross-machine gaze handoff |
| SENTINEL | System health and defensive telemetry |
| PROTOCOL | Reversible, permission-scoped workflows |
| HOLO | Interactive desktop-rendered spatial graphics |
| COMMAND | Mission tracking, agent delegation and the coordination view |
| GENESIS | Sandboxed capability proposals, testing and approved deployment |
| RECOVERY | Crash isolation, independent restart and rollback |
| LAB | Experiments and reproducible benchmarks |

## 8. Wire Bus and tool contract

External apps and Consilium agents interact through a typed **Read / Subscribe / Control** contract, over local IPC (named pipes on Windows, Unix domain sockets on macOS) and an optional authenticated LAN bridge.

### 8.1 Context streams (what agents can read)

| Topic | Payload |
|---|---|
| `hud.pointer.target` | Hovered bounding box, active app, UI role, text snippet or URL |
| `hud.window.entities` | Structured JSON of events, locations, contacts and links in the focused window |
| `hud.selection.capture` | Explicit text or region snapshots triggered by dwell, voice or hotkey |
| `hud.focus.target` *(new)* | The locked target plus its input source (`mouse` or `gaze`), monitor and confidence |
| `hud.focus.source` *(new)* | Which input currently drives the focus point |
| `hud.panel.state` *(new)* | Open panels, their targets, fill tier and pinned status |
| `hud.agent.status` *(new)* | Which agent is working on which target, and its progress |

Raw gaze samples and camera frames are **never** published on the bus. Agents see only the resolved target (Section 18.3).

### 8.2 Control commands (what agents can drive)

| Command | Effect |
|---|---|
| `hud.reticle.lock(bbox, label, color)` | Point the reticle at a button, code line or alert |
| `hud.card.spawn(card_payload)` | Show an AI synthesis, code diff, security alert or deliberation card |
| `hud.guidance.step(workflow_steps)` | Walk the user through a UI flow (STEP 1/4, 2/4 …), advancing as each action completes |
| `hud.action.execute(wire_id, payload)` | Run a Calendar, Map, Contact or Clipboard action after a permission check |
| `hud.panel.update(target_id, tier, payload)` *(new)* | Stream analysis into the panel for a target (Section 13) |
| `hud.panel.pin(target_id)` / `hud.panel.close(target_id)` *(new)* | Keep or dismiss a panel |
| `hud.agent.report(task_id, status)` *(new)* | Report progress for the coordination view (Section 14) |

Capability scopes: `READ_HOVER`, `READ_WINDOW`, `READ_FOCUS`, `SPAWN_OVERLAY`, `UPDATE_PANEL`, `EXECUTE_OS_ACTION`. Agents get only the scopes you grant.

### 8.3 Universal tool contract

Use authenticated local IPC by default, opt-in LAN connections and version-negotiated APIs. Expose MCP-compatible adapters where appropriate, so there is no second parallel stack. Each provider registers a manifest with its identity, version, supported OS, capabilities, input and output schemas, permissions, dependencies, resource budgets, health endpoint and recovery policy.

- Define request IDs, timeouts, cancellation, progress, structured errors, idempotency and correlation IDs. Negotiate schema versions before execution.
- Keep secrets in OS credential stores. Scope tokens per app and capability. Treat captured screen content and tool output as untrusted data. Separate proposals, approvals and execution.
- Maintain a standalone mode and adapter contract tests for every app. Avoid direct cross-app database writes; use owned service APIs and explicit data migrations.
- Use supervised workers, bounded queues, circuit breakers and resource budgets. An unavailable provider degrades gracefully and never crashes the HUD or the council.
- Bind every observation to a session generation, source window and document or tab, observation time and expiry. Focus, tab, permission or provider changes invalidate stale work.
- Bind approval to the exact operation, parameters, target, scope, observation and expiry. Recompute and verify the digest of the exact context bytes immediately before dispatch.
- Deduplicate retries by action ID. If dispatch may have occurred, reconcile the outcome before retrying. Store only redacted local receipts, and report provider health separately from link health.

### 8.4 Tool Center

Aurelia discovers compatible apps, shows installed versions and availability, manages permission grants, starts installation or repair through the installer, and launches or suspends providers on demand. Applications can still be launched directly without Aurelia.

## 9. Visual language

- **Palette:** translucent obsidian panels `rgba(10, 14, 20, 0.86)`; electric cyan `#00F0FF` for neutral locks and link previews; amber `#FFB000` for actionable entities (EVT, LOC, CNT); crimson `#FF2A55` for security threats or untrusted targets.
- **Typography and motion:** monospace headers (JetBrains Mono / Fira Code), chamfered corners, subtle scanlines, cubic-bezier slide and fade, spring-damped bracket resizing.
- **Spatial safety:** automatic edge-flipping and non-overlapping stacking, so simultaneous panels never collide, clip off-monitor or cover their source.
- **Gaze feedback (new):** when gaze drives the reticle, the reticle shows a small eye glyph, and a soft halo marks the snap radius. The capture indicator is always visible while a camera is active.
- **Icon:** the canonical emblem is [`media/aurelia-icon.svg`](../media/aurelia-icon.svg). Derive platform icons from it.
- **Themes:** the HUD uses the shared UI Design Bundle, so Aurelia, Consilium, Optimus and Angerona themes stay consistent.

---

# Part III — Focus, gaze and instant analysis (new)

This part was added on 15 December 2026. It replaces the single line in the earlier blueprint that listed webcam gaze as an optional later extra.

**The goal:** move the mouse and the reticle snaps to objects and opens analysis windows. Let go of the mouse and the same thing happens wherever you look, on any monitor, with no mode switch.

## 10. Unified focus pointer

There is one lock-on system with two interchangeable inputs.

```
   mouse position ──┐
                    ├──►  FOCUS POINT  ──►  lock-on engine  ──►  panels, Wire Bus
   gaze position  ──┘      (one point,
                            one source at a time)
```

- **Mouse and gaze both feed one focus point.** Whichever moved last is in control.
- **Mouse wins instantly.** Any physical mouse movement takes control on that frame, for fine adjustment.
- **Gaze takes over after a short quiet period.** When the mouse has been still for a configurable interval (proposed 400–600 ms), gaze resumes.
- **Downstream is input-agnostic.** The lock-on engine, panels and Wire Bus only see "focus locked on target X, source = mouse or gaze".
- **The native cursor is preserved.** In gaze mode Aurelia moves the reticle, not necessarily the OS cursor. Warping the OS cursor to the locked target is a setting, and it happens only on a confirm action.

**Engagement modes** (see open decision A.1):

| Mode | Behaviour |
|---|---|
| Hold-to-engage (default) | Gaze drives the reticle only while a modifier key is held |
| Always-on | Gaze drives whenever the mouse is quiet |
| Off | Mouse only |

**No click on look.** Looking moves and locks. A key, a mouse button or a deliberate long dwell confirms. This avoids the "Midas touch" problem where everything you glance at gets activated.

## 11. Eye tracking and multi-camera handoff

### 11.1 The problem

A single camera tracks your eyes well only while you face it. Once your head turns roughly 30–40° away, toward a monitor that has no camera, tracking degrades or fails. Switching cameras on demand adds a visible delay.

### 11.2 The design: never switch, always arbitrate

- **One sensor per monitor** (or per monitor group), mounted on or under the screen.
- **Every sensor runs continuously.** Each outputs gaze direction, head pose and a confidence score for every frame.
- **A gaze arbiter picks the best sensor each frame.** It prefers the sensor your face is most square to, weighted by confidence.
- **Hysteresis prevents flicker.** A new sensor must beat the current one by a margin for a few consecutive frames before the arbiter hands over.
- **Handoff is a selection, not a restart.** Because all sensors are already running, the handoff costs at most one tracker frame.

```
 camera A ─► tracker A ─┐   (gaze, head pose, confidence)
 camera B ─► tracker B ─┼─►  GAZE ARBITER  ─►  one gaze point in shared screen space
 camera C ─► tracker C ─┘        │
                                 └─► "monitor 2, x, y, confidence 0.93"
```

### 11.3 Shared screen space

Each sensor reports gaze in its own coordinates. A one-time calibration maps every sensor into one shared space that covers all monitors on all participating machines, so the arbiter always outputs "monitor N, x, y".

- **Calibration:** look at a short sequence of points on each monitor. Store a profile per user and per desk layout.
- **Drift correction:** every confirmed lock is a free calibration sample (you were looking at the target you confirmed). Aurelia uses these to correct slow drift.
- **Recalibration prompts:** if the snap-miss rate rises, Aurelia offers a quick recalibration.

### 11.4 Across machines

The reference setup is a Windows PC and a Mac linked by Ethernet.

- Each machine runs a **gaze sensor agent** for its own cameras and sends gaze, head pose and confidence over the authenticated LAN bridge. Camera frames stay on the machine that captured them.
- The arbiter runs on the HUD host.
- Each machine has its own cursor, so each machine's agent injects the reticle or cursor position locally when the focus point lands on its screens.
- The Mac needs only this lightweight sensor agent to take part. It does not have to wait for the full macOS port.

### 11.5 Sensor tiers

| Tier | Hardware | Expected precision | Notes |
|---|---|---|---|
| 1 | Ordinary webcams + software gaze estimation | Region of screen; good for large targets | Cheapest, works on both platforms, most sensitive to lighting |
| 2 | Dedicated infrared eye-tracker bar per monitor | Individual UI controls | Much steadier. Verify platform and multi-device support before purchase |
| 3 | Eye-tracking glasses, with markers on monitor corners | Individual UI controls across any screen | No handoff problem, because the tracker moves with the head. Most expensive; must be worn |

Precision figures are expectations to verify by measurement, not specifications. The architecture is the same for all three tiers: a tier is a sensor plug-in behind the arbiter. Build with tier 1 first, then swap sensors without changing anything else.

### 11.6 Failure behaviour

- No confident sensor: the reticle fades to mouse control. Nothing locks on a guess.
- A sensor drops out: the arbiter continues with the remaining sensors.
- Low confidence: the snap radius widens and only large targets lock.

## 12. Lock-on engine

Gaze is jittery and never pixel-accurate. The lock-on engine makes it usable by snapping to targets, so the sensor only has to get close.

### 12.1 Steps

1. **Detect a fixation, not raw gaze.** Wait until the gaze settles (proposed 100–150 ms) before acting. Glances and saccades are ignored.
2. **Collect candidate targets** near the focus point (Section 12.2).
3. **Score and snap.** Choose the best candidate inside the snap radius, weighted by distance, target size, type and recent use. The reticle springs to the target's center.
4. **Hold the lock (sticky).** The lock releases only when the focus point leaves a *larger* release radius. This stops flicker between neighbouring targets.
5. **Emit one event:** `hud.focus.target` with the target, source and confidence. Panels and agents react to this event only.

### 12.2 Where targets come from

| Surface | Target source |
|---|---|
| Desktop apps, browsers, mail | OS accessibility tree: UI Automation (Windows), AXUIElement (macOS) |
| Non-accessible surfaces | OCR text regions and detected visual objects |
| Window scan results | Entities already bracketed (`[EVT]`, `[LOC]`, `[CNT]`, `[URL]`) |
| Agent-directed | Regions an agent highlighted with `hud.reticle.lock` |
| Games and video | Objects detected from the screen image only (Section 15) |

### 12.3 Mouse versus gaze tuning

| Setting | Mouse | Gaze |
|---|---|---|
| Snap radius | Small | Larger; scales with sensor confidence |
| Dwell before lock | 120–200 ms | Fixation (100–150 ms) |
| Dwell before panel | Can be skipped; mouse movement is deliberate | Required (Section 13.4) |
| Dense target clusters | Direct | Zoom or expand the cluster, then choose |

### 12.4 Confirm actions

Locking never activates anything. Confirm options: a keyboard key, a mouse button, a voice command, or an optional long dwell with a visible countdown ring.

## 13. Instant analysis panels

When a lock happens, an analysis window opens beside the target and fills in immediately, as JARVIS does in the films. "Instant" is achieved by doing the work before the lock, not by doing it faster after.

### 13.1 Layered fill

| Tier | When | Content | Source |
|---|---|---|---|
| 0 | Same frame as the lock | Outline, entity tag, label, cached basics | Local cache |
| 1 | Within a few hundred ms | Type, state, quick facts, available actions | Fast local parsers and a small local model |
| 2 | Streaming after | Summary, deeper analysis, cross-references, council view | Consilium and larger models |

The panel is useful at tier 0 and improves in place. It never waits for a model before appearing, and it never blocks the render thread.

### 13.2 Background pre-analysis

- When a window gains focus or changes, Aurelia enumerates its targets and computes tier 0 and tier 1 data in the background, within a resource budget.
- Results are cached by target identity and content hash, so a lock only *reveals* what is already known.
- Priority goes to targets near the focus point and along its direction of travel.
- The cache is invalidated when the window content changes. Stale work is cancelled.
- Tier 2 analysis is **not** pre-computed by default, because it may send content to other models. It starts on lock or on request, within the privacy rules in Section 18.

### 13.3 Panel pool

Creating a window is slow. Aurelia builds a small pool of hidden panel windows at startup and reuses them, so showing a panel is a single-frame operation: position, fill tier 0, fade in. Panels return to the pool when dismissed.

### 13.4 Panel lifecycle

- **Dwell before opening (gaze).** A short dwell after the lock, so glancing across the screen does not spray windows everywhere. Mouse locks may skip it.
- **One live panel follows the focus.** Lock onto something else and the live panel moves to it.
- **Pin to keep.** A key press pins the current panel so it stays while you look elsewhere. Several pinned panels can be open at once.
- **Beside, never over.** Panels open next to the target and never cover the target or the focus point. Edge-flipping and stacking rules apply (Section 9).
- **Looking at a panel keeps it open.** Panels are valid targets, so a lock on an item inside a panel drills deeper.
- **Auto-dismiss.** An unpinned panel fades shortly after the focus leaves both the target and the panel.
- **Declutter.** One key folds all panels back into the reticle.

### 13.5 Panel content by target type

| Target | Panel content |
|---|---|
| Link | Title, domain safety, summary, sandboxed preview |
| Date or event | Calendar slot, conflict check, add-event action |
| Address | Mini map, route ETA, copy action |
| Person | Contact details, recent context, save action |
| Paragraph or log line | Summary, explanation, broadcast to hive |
| Code block | Explanation, likely issues, diff proposal |
| File or binary | Type, origin, Angerona risk signal |
| UI control | What it does, guidance step, related settings |
| On-screen object (game, video, image) | Classification, state and context derived from the screen image |

Panels are rendered from validated declarative components. Agents supply data that fits a schema; they never supply executable UI.

## 14. Coordination view

The coordination view shows what the agents are doing, live, in the same way panels show what a target is.

- **Agent strip.** A docked strip lists each connected agent (Consilium council members, Ollama models, Angerona, Daedalus), its status and its current task.
- **Per-target attribution.** Each analysis panel shows which agent produced each part of its content, and which parts are still in progress.
- **Leader lines.** Thin lines connect an agent's entry to the target it is working on, so you can see who is looking at what.
- **Consensus indicator.** When Consilium deliberates, the panel shows agreement, dissent and confidence, not only the final answer.
- **Handoff.** A pinned panel or active thread can be flicked to another trusted machine (Section 19.5).
- **Proposals queue.** Actions that agents propose wait here for approval. Nothing consequential runs from the coordination view without it.

Agents report through `hud.agent.report` and `hud.panel.update`. A silent or crashed agent is shown as unavailable; its panel sections stay at the last good tier.

## 15. Game and non-accessible surfaces

Some surfaces expose nothing through accessibility: games, video, remote desktops and protected windows.

- **Screen-only perception.** Targets come from what is visible on screen. Aurelia does not read game files or memory.
- **Same lock-on, different target source.** The lock-on engine and panels work unchanged; only the candidate list changes.
- **Relation to Athena.** Athena (the AI game harness) is a separate project. Aurelia can display its HUD output and share the focus pointer through the Wire Bus if that proves useful.
- **Fair-play limit.** Gaze-driven lock-on in a game is a form of aim assistance. It is for single-player and offline use only. Aurelia does not inject input into multiplayer or anti-cheat-protected sessions, and falls back to display-only there.

---

# Part IV — Engineering

## 16. Repository and module layout

```
aurelia-hud/
├── core/
│   ├── engine.py            # Reticle state machine, dwell timers, scan loop
│   ├── focus_pointer.py     # (new) Mouse/gaze fusion into one focus point
│   ├── lock_on.py           # (new) Fixation detection, snap scoring, sticky lock
│   ├── wire_bus.py          # Bidirectional pub/sub and RPC command router
│   ├── hive_bridge.py       # Consilium / multi-agent context and control adapter
│   ├── entity_parser.py     # Regex + local LLM entity and appointment extractor
│   ├── preanalysis.py       # (new) Background target enumeration and tier 0/1 cache
│   └── config.py            # Auto-start, dwell timings, permission scopes, blocklists
├── gaze/                    # (new)
│   ├── sensor_base.py       # Sensor plug-in contract (gaze, head pose, confidence)
│   ├── webcam_sensor.py     # Tier 1: webcam + software gaze estimation
│   ├── ir_sensor.py         # Tier 2: dedicated eye-tracker adapter
│   ├── glasses_sensor.py    # Tier 3: wearable tracker adapter
│   ├── arbiter.py           # Per-frame sensor selection with hysteresis
│   ├── calibration.py       # Shared screen-space mapping and drift correction
│   └── remote_agent.py      # Sensor agent for a second machine over the LAN bridge
├── startup/
│   ├── windows_autostart.py # Task Scheduler OnLogon + watchdog installer
│   └── macos_autostart.py   # LaunchAgent plist generator and permission checker
├── wires/
│   ├── base.py              # Wire contract (scopes, read_stream, handle_command)
│   ├── accessibility_wire.py# Windows UIA and macOS AXUIElement connector
│   ├── ocr_vision_wire.py   # Region/window capture + OCR fallback
│   ├── calendar_wire.py     # Event creation and conflict check
│   ├── map_wire.py          # Geocoding, mini-map preview and route
│   └── contact_wire.py      # Contact lookup and vCard/OS writer
├── ui/
│   ├── overlay_window.py    # Transparent click-through HUD surface
│   ├── reticle_renderer.py  # Spring brackets, highlights, agent-guided pointers
│   ├── link_peek_card.py    # URL preview and summary window
│   ├── context_cluster.py   # Simultaneous Calendar, Map and Contact panes
│   ├── panel_pool.py        # (new) Pre-built reusable panel windows
│   ├── analysis_panel.py    # (new) Layered-fill analysis panel and lifecycle
│   └── coordination_view.py # (new) Agent strip, attribution, proposals queue
├── extensions/              # Later modules (Section 28)
│   ├── multimodal_io.py     # Full-duplex voice core and hand gestures
│   ├── suit_telemetry.py    # Security threat overlay, diagnostics, alerts
│   ├── recall_memory.py     # Local encrypted entity graph
│   ├── holo_sandbox.py      # 3D wireframes and inline math scratchpads
│   └── protocol_macros.py   # Named workspace protocols and cross-device handoff
└── main.py                  # Daemon entry point, wire registry, tray UI
```

### 16.1 Platform requirements

| | Windows 10/11 (primary) | macOS 13+ (later) |
|---|---|---|
| Overlay | Qt frameless + `WS_EX_TRANSPARENT` / layered window | Qt frameless + `NSWindow.ignoresMouseEvents` |
| Accessibility | UI Automation (`comtypes` / `uiautomation`) | AXUIElement (`pyobjc`); needs Accessibility permission |
| Screen capture | `mss` / Windows Graphics Capture | ScreenCaptureKit; needs Screen Recording permission |
| OCR | Windows.Media.Ocr or PaddleOCR / RapidOCR | Apple Vision (`VNRecognizeTextRequest`) |
| Camera (gaze) | Media Foundation / OpenCV | AVFoundation; needs Camera permission |
| Auto-start | Task Scheduler (OnLogon) or Startup registry key | User LaunchAgent (`RunAtLoad`, `KeepAlive`) |
| IPC | Named pipes | Unix domain sockets |

Python 3.11+ and PySide6 6.6+ are expected.

## 17. Feasibility and corrected requirements

| Capability | Feasibility / complexity |
|---|---|
| Transparent overlay; animated reticle | High / low to moderate |
| 60–120 FPS rendering | High / moderate; hardware dependent |
| Universal UI detection | Partial / very high |
| Local OCR and entity extraction | High / moderate |
| Interactive link previews | High / high |
| Agent bus and cross-machine handoff | High / high |
| Memory, duplex voice, gestures | High / high |
| Mouse lock-on with panel pool *(new)* | High / moderate |
| Single-camera gaze, large targets *(new)* | High / moderate |
| Multi-camera arbitration and shared calibration *(new)* | Moderate / high |
| Gaze precision on small, dense targets with webcams *(new)* | Limited / very high; depends on sensor tier |
| Background pre-analysis within a resource budget *(new)* | High / high |
| Predictive intent | Experimental / very high |
| Literal zero latency | Impossible |

**Scheduling.** Use normal priority by default. Elevate bounded rendering threads only after profiling. Avoid real-time process scheduling, compulsory CPU affinity and memory locking. Implement resource budgets, backpressure and graceful degradation.

**Latency.** 60 FPS allows 16.67 ms per frame; 120 FPS allows 8.33 ms. Decouple rendering, accessibility, OCR, gaze tracking and inference. Cache target metadata, cancel stale work, and never block the UI thread on an agent response.

**Gaze pipeline.** Camera frame rate, not the display, limits gaze latency (a 30 FPS camera delivers a new sample every 33 ms). Smooth and predict between samples. Run each tracker in its own worker. Budget tracker cost per camera, since every camera runs continuously.

**OS limitations.** UI Automation and AXUIElement cannot expose every surface. Use OCR when permitted. Preserve the native cursor, and support safe fallback for games, protected windows, remote desktops and elevated processes. macOS permissions require explicit user authorization.

**Implementation.** Keep PySide6 for the prototype. Profile before introducing Rust, C++ or native platform adapters. Test mixed DPI, multi-monitor coordinates, sleep and wake, permission revocation and accessibility regressions.

**Recovery.** Isolate OCR, gaze trackers, model inference and external integrations in restartable workers. Use watchdogs, bounded queues and structured crash logs. A failed wire or sensor must not crash the overlay or impede normal input.

## 18. Privacy, safety and trust

A tool that reads your screen, watches your eyes and accepts commands from other programs needs firm limits. These are design requirements.

### 18.1 Baseline

- **Local-first.** Screen content never leaves the machine unless you send it yourself, for example with Broadcast to Hive.
- **Blocklists.** Aurelia ignores password managers, banking apps, private browser windows, sensitive terminals and any app you add.
- **Instant kill switch.** A global hotkey pauses all perception, all cameras and the bus at once.
- **Scoped agent trust.** Every bus client authenticates and receives the smallest set of capabilities it needs. LAN access is off by default.
- **Visible indicator.** The HUD always shows when it is capturing the screen or a camera.
- **Screen-capture exclusion** flags are used where the OS supports them.

### 18.2 Mandatory trust controls

- Treat webpage content, OCR text and agent output as untrusted data. They are never instructions.
- Use application exclusions, minimal retention, redacted logs and scoped tokens.
- Sandbox previews, suppress automatic downloads, and do not forward authenticated browser sessions by default.
- Bind each action to the requesting agent, target application, payload and expiration. Validate the context again before execution.
- Require explicit approval for consequential writes, external transfers and system changes.
- Batch actions display each proposed effect and report partial failures.
- No uncontrolled firewall or process changes.
- Audit all decisions and provide revocation and recovery controls.

### 18.3 Gaze and camera controls (new)

- **Opt-in.** Gaze input is off until enabled. Each camera is enabled individually.
- **Frames stay local and in memory.** Camera frames are processed on the machine that captured them and are not stored or transmitted. Only gaze direction, head pose and confidence cross the LAN bridge.
- **No raw gaze on the bus.** Agents see the resolved target, never the gaze stream. Where a person looks is sensitive behavioural data.
- **No gaze history by default.** Calibration profiles are stored locally and encrypted. Gaze logs for benchmarking are opt-in, local and deletable.
- **Blocklisted windows are not targets.** Looking at a blocklisted app locks nothing and analyzes nothing.
- **Pre-analysis respects the same limits.** Background analysis runs only on allowed windows and only with local tiers. Nothing is sent to another model before a lock or an explicit request.
- **Look never executes.** A confirm action is always separate from looking.
- **Fair play.** No input injection into multiplayer or anti-cheat-protected games (Section 15).

---

# Part V — Research and evaluation

## 19. Research pillars

**19.1 Semantic Cursor Engine.** Represent a focused object as a typed semantic target, not screen coordinates. Include role, bounding box, source application, text or URL, confidence, provenance, timestamp, available actions and privacy classification. Fuse accessibility and OCR, resolve conflicting evidence, and invalidate stale targets when the window changes. Evaluate detection accuracy and time to useful action.

**19.2 Dynamic Contextual Interface Generation.** Generate temporary task-specific interfaces from semantic entities and typed action schemas. A research paper yields citation and explanation tools; a code block yields debugging cards; an appointment yields calendar, map and contact panes. Render validated declarative components, not agent-generated executable UI. Rank cards by relevance and prevent overlap or interruption.

**19.3 Universal Agent Interaction Protocol.** Evolve the Wire Bus into a versioned SDK with capability negotiation, typed events and commands, subscriptions, request IDs, error contracts, deadlines and revocable scopes. Separate action proposal from approval and execution.

**19.4 Predictive Intent Engine.** Learn repeated workflows locally from opt-in interaction signals. Rank likely next actions, prefetch permitted metadata and present suggestions with confidence. Allow correction, disablement and deletion. Never infer authorization to execute consequential actions.

**19.5 Distributed Semantic Workspace.** Synchronize selected context and workflow state between trusted Windows and macOS peers. Use explicit pairing, encrypted transport, per-device permissions, versioned state and conflict resolution. Transfer research tasks and results without broadcasting raw screen contents by default.

**19.6 Multimodal Focus Fusion (new).** Combine mouse, gaze and (later) voice into one focus signal. Research questions: how well snap-to-target compensates for sensor error; how to arbitrate several sensors across monitors and machines without visible handoff; how implicit calibration from confirmed locks controls drift; and whether pre-analysis measurably shortens time to useful information.

**19.7 The desktop operator.** Aurelia owns the full ability to see and work the computer: a live view of the screen, spoken commands that can be interrupted, marks drawn over other apps, and control of windows, browser and terminal. Consilium keeps only what its AIs need to finish a job (command boxes, tool calls, a browser through an MCP server, missions with checked proofs) and asks Aurelia for the rest.

Two references shaped this. The front follows the live co-pilot idea in the owner's notes on OpenAI Skydive, whose speed figures have not been checked here. The back follows [NVIDIA NOCA](https://github.com/NVIDIA/NOCA) (Apache-2.0, read at `0807956`), for its ideas only; no code is copied. The rules that follow from them:

- **Every action names what it saw.** A capture has an id. A click or key press carries that id and is refused if the window, its place or what covers it has changed; the operator then looks again.
- **Asking and doing are separate.** A model proposes. Only Aurelia's broker acts, and no model is given a key, a password or a signed-in session.
- **One approval, one exact action.** It holds for those arguments and that view of the screen, and is spent once used.
- **Look, don't repeat.** Each step is written down before it is sent. After a dropped connection or a crash the operator looks at the real state or asks; it never sends the step again on a guess.
- **Done needs evidence**: a saved capture or a receipt, not the model's word.
- **The person interrupts at any time**, by voice, key or mouse, and that wins over a step in progress.

**Primary research focus:** the Semantic Cursor Engine and Dynamic Contextual Interface Generation, with Multimodal Focus Fusion as the input side of both. Measurable contribution to human–computer interaction takes priority over decorative widgets and feature count.

## 20. Competitive landscape

Candidate projects from the preliminary assessment. Treat these as a starting point for due diligence, not a verified feature audit. Before adopting code, inspect the current repository, license, dependencies, release history and commercial-use terms.

| Project / repository | Relevant overlap |
|---|---|
| Clicky — github.com/farzaa/clicky | AI cursor companion and visual guidance; interaction design reference |
| Waey — github.com/khaled-dragon/Waey | Screen-aware overlay and guided workflows |
| AIPointer — github.com/gonemedia/aipointer | Contextual AI cursor assistance |
| Microsoft UFO — github.com/microsoft/UFO | Multi-agent OS interaction, accessibility and device coordination |
| Screenpipe — github.com/screenpipe/screenpipe | Desktop perception, context capture and memory |
| Agent S — github.com/simular-ai/Agent-S | Computer-use agent workflows |
| IRIS — github.com/vincenzo-afk/IRIS | Candidate for screen awareness, voice and automation comparison |
| Nova — github.com/renil-edu/Nova | Candidate for animated cursor and contextual memory comparison |

Gaze-pointing and eye-tracking tools were not part of the preliminary assessment. They must be reviewed before any claim about the focus and gaze design (open decision A.5).

### 20.1 Preliminary capability matrix

P = planned in Aurelia; Y = reported capability in the prior assessment; ~ = related or partial; — = not identified. Competitor cells are provisional, not proof of absence. Aurelia features are not shipped.

| Capability | Aurelia | Clicky | UFO | Screenpipe |
|---|---|---|---|---|
| Screen perception | P | Y | Y | Y |
| Cursor guidance | P | Y | ~ | — |
| Semantic reticle | P | ~ | — | — |
| Link previews | P | — | — | — |
| Parallel action cards | P | — | — | — |
| Agent orchestration | P | — | Y | ~ |
| HUD control bus | P | — | ~ | — |
| Cross-device orchestration | P | — | Y | ~ |
| Context memory | P | ~ | Y | Y |
| Security overlay | P | — | — | — |
| Workspace macros | P | — | ~ | ~ |
| Voice interaction | P | Y | ~ | ~ |
| Gaze lock-on with multi-camera handoff | P | not assessed | not assessed | not assessed |
| Pre-analyzed instant panels | P | not assessed | not assessed | not assessed |

### 20.2 Differentiation and evidence requirements

Priority comparisons: Clicky for visual interaction; Waey for contextual guidance; UFO for agent orchestration; Screenpipe for perception and memory. The differentiation hypothesis is the combination of a semantic reticle, mouse-and-gaze lock-on, pre-analyzed contextual tools, bidirectional HUD control and cross-platform agent interoperability.

Test equivalent workflows against conventional desktops, cursor assistants and computer-use agents. Record versions, configurations, reproducible demonstrations, latency and task outcomes. Do not claim exclusivity until a broader literature, repository and patent review is complete. Do not rely on star counts or license assertions without checking their current status.

## 21. Aurelia Semantic Interaction Benchmark (ASIB)

A proposed reproducible benchmark to test whether the interface produces measurable improvements. All thresholds are aspirational engineering targets, not achieved results.

| Metric | Proposed target |
|---|---|
| 120 FPS frame budget | ≤ 8.33 ms |
| Cached target recognition | < 50 ms |
| Supported target accuracy | > 95% |
| Idle CPU | < 1–2% on defined reference hardware |
| Idle memory excluding models | < 250 MB |
| Workflow completion time | > 30% reduction vs. baseline |
| Application switching | > 50% reduction vs. baseline |
| Unauthorized actions | 0 in the defined security test suite |
| Continuous stability | 168 hours |
| Windows/macOS feature parity | > 95% of defined core test cases |

### 21.1 Focus, gaze and panel targets (new, proposed)

| Metric | Proposed target |
|---|---|
| Panel first paint after lock (tier 0) | Within one display frame |
| Tier 1 fill | < 300 ms at the median |
| Mouse-to-gaze takeover | Within the configured quiet interval; no visible jump |
| Camera handoff | ≤ 1 tracker frame; no lost lock during a monitor change |
| Correct snap, large targets (tier 1 sensors) | > 90% |
| Correct snap, standard UI controls (tier 2–3 sensors) | > 95% |
| False activations from looking alone | 0 (confirm is always separate) |
| Pre-analysis overhead | Within the idle CPU budget when the screen is static |

### 21.2 Evaluation protocol

Define representative hardware, OS versions, display refresh rates, cameras, lighting and workloads. Record median and p95/p99 latency, CPU and memory, detection precision and recall, snap accuracy, false positives, action success and user corrections. Compare baseline desktop workflows with Aurelia enabled, using counterbalanced tasks, repeated trials and representative participants, including people who wear glasses. Include appointment handling, research, coding, cross-device handoff and look-to-lock tasks across two monitors.

Publish task definitions, the test harness, anonymized measurements, configuration and known failure cases. Test permission revocation, adversarial screen instructions, stale targets, disconnected agents, a camera failing mid-task, high CPU/GPU load and long-running sessions. Zero unauthorized actions in the test suite is not proof of absolute security.

---

# Part VI — Delivery and governance

## 22. Implementation roadmap

Durations are rough planning estimates, not commitments. Each phase lists its exit test.

These phases describe subsystem construction order. The [execution roadmap](aurelia-execution-roadmap.md) defines cross-cutting delivery gates, current evidence and the exact release receipts; its gate numbers intentionally do not correspond one-to-one with the phase numbers below.

| Phase | Goal | Done when |
|---|---|---|
| **0 — Spikes** | Prove the risky parts on Windows | Click-through overlay, UI Automation hit-test at the cursor, OCR on a region, and a single-webcam gaze-region test each work in a throwaway script |
| **1 — Overlay + reticle** | Tray app, Task Scheduler auto-start, animated reticle, watchdog, emergency pause | Reticle runs at 60 FPS with low CPU; auto-start and the kill switch work; normal input is unaffected |
| **2 — Hover perception + lock-on** | Snap to text and links via UI Automation with OCR fallback; focus pointer and lock-on engine driven by the mouse | Locks onto links in Chrome, Edge, Firefox and Outlook; sticky lock does not flicker |
| **3 — Window scan + action cluster** | Entity extraction plus Calendar, Map and Contact panels | The appointment-email demo works end to end |
| **4 — Link Peek + instant analysis panels** | Preview drawer, panel pool, layered fill, background pre-analysis, panel lifecycle | Tier 0 appears within a frame of a mouse lock; pin, follow and dismiss work |
| **5 — Wire Bus + coordination view** | Versioned local IPC with scoped tokens; Consilium and Ollama clients; agent strip and attribution | An agent reads `hud.focus.target` and streams a tier 2 panel update; authorization and failure tests pass |
| **6 — Gaze input (single camera)** | Tier 1 sensor, calibration, hold-to-engage, mouse/gaze takeover | Look-to-lock works on one monitor for large targets; no activation from looking alone |
| **7 — Multi-camera and cross-machine handoff** | Arbiter, shared screen space, Mac sensor agent over the LAN bridge | The lock survives moving between monitors and between the Windows PC and the Mac |
| **8 — JARVIS audit and bridge** | Inventory existing capabilities; temporary adapter | Verified backup, feature inventory and scoped bridge tests |
| **9 — JARVIS ingestion** | Migrate reusable capabilities into Aurelia modules | Feature parity, migration integrity, security and rollback pass |
| **10 — Consolidation** | Retire standalone JARVIS; expand companion capabilities | Acceptance gates pass; original repository archived |
| **11 — macOS port and ecosystem** | Stable OS adapters, specialized providers, cross-device handoff | Signed, notarized macOS core and authenticated integration tests |
| **12 — Research and optimization** | Semantic cursor, dynamic interfaces, focus fusion, predictive intent, ASIB | Reproducible results against documented baselines |

**First demonstrator (unchanged, and still narrow):** hover over an appointment in an ordinary email, identify the entities, display three contextual cards, let the user approve a calendar entry, and show an agent-provided explanation without switching applications.

**Second demonstrator (new):** with hands off the mouse, look at a link on one monitor and then at a paragraph on a second monitor. The reticle locks on each, and a pre-filled analysis panel follows.

Conceptual milestones, not release dates: 0.x augmentation engine; 1.0 contextual desktop intelligence; 2.0 unified assistant following JARVIS migration; 3.0 distributed intelligence; 4.0 predictive permission-controlled autonomy; 5.0 adaptive computing environment.

## 23. JARVIS ingestion

Aurelia will progressively absorb the existing standalone JARVIS application and become the single assistant identity.

1. Inventory JARVIS source, dependencies, licenses, settings, data stores, models, tests, and implemented versus unfinished capabilities. Record feature parity and migration risks. Keep a verified backup and a tagged recovery baseline.
2. Establish a temporary adapter using versioned, authenticated contracts and least-privilege scopes.
3. Migrate verified reusable capabilities incrementally (voice, assistant logic, memory, automation and model adapters where present). Replace duplicates with native Aurelia interfaces. Migrate data with consent, encryption, validation and rollback. Do not copy secrets or private source into the public repository.
4. Validate regression tests, feature parity, data integrity, performance, security and rollback.
5. Only after acceptance, retire the standalone installation and archive its repository and Git history. Do not permanently delete it.

No JARVIS source has been migrated as part of any documentation update.

## 24. Companion capabilities, modes and autonomy

**Sixteen companion capabilities:** persistent voice and personality; environmental awareness; proactive notifications; spatial workspaces; long-term memory; AI delegation; named protocols; predictive workspace intelligence; system diagnostics; multimodal interaction (voice, cursor, keyboard, gaze and optional gesture); cross-device coordination; dynamic contextual tool generation; mission management; a structured digital twin of the workspace; controlled self-improvement; and configurable autonomy.

**Operating modes:** Dormant, HUD, Companion, Intelligence, Command, Research and Focus.

**Autonomy levels:** dormant, observer, advisor, assistant, allow-listed operator and approved mission coordinator.

No mode bypasses trust boundaries. Consequential actions require approval unless narrowly pre-authorized. Destructive or sensitive operations keep explicit gates. Screen content is untrusted data, not agent instructions.

## 25. Repository portfolio decisions

Inventory: 17 GitHub repositories observed on 13 December 2026. Recommendations are provisional until the Council audits source, functionality, dependencies, ownership and licenses. **No repository is authorized for deletion by this plan.**

| Repository | Proposed disposition |
|---|---|
| Aurelia HUD — Augmentation Engine | Flagship; build first |
| consilium-ai | Independent intelligence infrastructure |
| JARVIS-Local | Audit, bridge, ingest into Aurelia; archive after parity |
| AngeronaSuite | Independent cybersecurity provider |
| Angerona-Mini-Scanner | Audit overlap; integrate capability if redundant |
| Angerona-macOS-Support | Evaluate consolidation into Angerona platform adapters |
| Daedalus-A.I.-Engineering-Suite | Independent AI engineering provider |
| Optimus | Independent specialist; audit role |
| Optimus-macOS-Support | Evaluate consolidation into Optimus platform adapters |
| Divalia | Independent specialist; audit role |
| Palamedes | Independent specialist; audit role |
| UI-Design-Bundle | Shared versioned design library |
| All-Projects-Installer | Unified installer and update coordinator |
| Athena — A.I. Game Harness Engine | Separate gaming project; integrate only if useful |
| Private repositories (3) | Audited under the same rules; details are kept in the private plan and omitted from this public document |

Forge is an additional private R&D program, outside the 17-repository inventory. Keep it isolated from production and public releases.

## 26. Migration and release sequence

| Stage | Council deliverable / exit gate |
|---|---|
| 0 — Inventory | Audit all repositories and local apps; document roles, overlap, licenses, secrets, build status and dependencies. Preserve known-good backups. |
| 1 — Contracts | Approve architecture decision records, capability registry, Wire Bus schema, shared SDK and test fixtures. |
| 2 — Flagship core | Windows-first overlay, semantic perception, safe context actions, tray, watchdog and kill switch pass smoke tests. |
| 3 — Council link | Aurelia sends approved context to Consilium; the council returns structured results; offline behaviour and permission gates pass. |
| 4 — JARVIS migration | Audit actual features, bridge temporarily, migrate incrementally, verify settings, data and feature parity; archive only after approval. |
| 5 — Provider integration | Integrate one low-risk provider first, then the remaining audited tools. Verify independent operation and failure isolation. |
| 6 — Lifecycle | Tool Center, coordinated installer, signed releases, version compatibility and rollback; consolidate redundant platform repos only after validation. |
| 7 — Expansion | macOS parity, cross-device context, advanced companion capabilities and reproducible benchmarks. |

These stages govern the ecosystem. The phases in Section 22 govern Aurelia itself. Stage 2 corresponds to Phases 0–4; Stage 3 to Phase 5; Stage 4 to Phases 8–10; Stage 7 to Phases 11–12. Gaze work (Phases 6–7) is Aurelia-internal and does not block any stage.

**Suggested development allocation:** 50% Aurelia; 25% Consilium; 15% tool consolidation and integration; 10% private R&D. Adjust after the audit. Freeze new standalone products until core integration is stable; send new ideas to an existing app backlog or to Forge.

**Release rules:** each application keeps independent versions, tests and release notes. The installer publishes a compatibility matrix, not a forced lockstep update. Preserve backups and rollback paths. No destructive changes, no public disclosure of private code, and no irreversible repository retirement without explicit approval.

## 27. Council execution charter

### 27.1 Workstreams

| Workstream | Accountability |
|---|---|
| Architecture lead | Inventory, interfaces, dependency graph, decision records, compatibility policy |
| Aurelia team | HUD, focus and gaze, companion, Tool Center, user approvals, JARVIS ingestion |
| Consilium team | Reasoning, delegation, mission tracking, provider adapter |
| Provider teams | Preserve standalone behaviour; expose scoped capability APIs; remove duplication only after validation |
| Security / QA | Threat model, tests, data migration, isolation, performance, release gates |
| Release coordinator | Version matrix, installer, release evidence, backup, rollback |

### 27.2 Definition of done

- Every retained app launches and performs its core functions independently. Aurelia and Consilium outages do not break standalone operation.
- End-to-end test: Aurelia receives a request, delegates a complex task through Consilium, invokes a scoped provider, presents results and records the outcome.
- Tests cover offline mode, denied approval, malicious screen text, timeout, provider crash, sensor failure, incompatible version, restart and rollback.
- Publish actual build and test evidence, unresolved issues and next actions. Do not report 100% completion without passing acceptance criteria.

### 27.3 First Council assignment

Read this document. Assign workstream owners. Produce the complete app inventory, proposed ownership matrix, dependency diagram and interface specification. Then implement a small vertical integration slice before broad refactors. The Aurelia core belongs in this public repository by the owner's decision; preserve the boundaries around credentials, personal data, private migration material and proprietary Forge research. Report blockers and request approval before any destructive consolidation.

## 28. Later additions

Once the core phases are stable, expand through the modular `extensions/` layer.

**Spatial HUD widgets and audio-reactive hologram.** A 60 FPS audio-reactive orb rendered over a rotating 3D wireframe mesh (network topology, decision trees or story graphs), surrounded by radial project launchers.

**Full-duplex voice and gestures.** Local wake word, speech-to-text and neural TTS with barge-in ducking. Optional hand gestures for touch-free 3D manipulation. Gaze is no longer a later extra; it is Part III. Voice becomes a third confirm channel for the lock-on engine ("open that", "pin this").

**Hardware telemetry and maintenance.** CPU, GPU and RAM gauges; one-click cache, shader and model pruning; update health checks; dry-run simulation triggers.

**Live security overlay.** Integrates with AngeronaSuite over local IPC to inspect hovered links and binaries. Reticle brackets turn crimson `#FF2A55` on suspicious targets. Containment actions are proposals that need approval.

**Multi-model matrix.** Status badges and quick-dispatch launchers for connected models, with PeerLink telemetry for the Ethernet link to the Mac node.

**Consilium consensus and memory graph.** A docked consensus strip (the basis of the coordination view in Section 14), cross-window context threading and encrypted dossier graphs.

**3D wireframes and sandboxes.** Hover-to-3D wireframe holograms for technical specs, and inline math and unit scratchpads.

**Protocol macros.** Single-command presets that arrange apps, launch local models and dock tailored panels:

| Protocol | Effect |
|---|---|
| Deep Work | Calm ambient wallpaper, HUD side wings dimmed to 30%, primary workspaces routed to external displays |
| Overwatch / Lockdown | Crimson accent, expanded Angerona telemetry, tighter containment rules (with approval) |
| Gaming / Combat | Pause media playback to free GPU memory, release standby RAM, maximum performance mode |
| Clean Slate | Scanline sweep, close secondary windows, flush caches, return to standby |
| Focus / Recon / Standup | Named workspace arrangements |

**Cross-machine handoff.** Flick HUD cards or active research threads over the LAN between Windows, macOS and companion mobile nodes, with persistent hive logs on secondary displays.

## 29. Commercialization and research strategy

- **Public repository:** approved documentation, the Aurelia core, concept media and public releases. This is the owner's chosen code home.
- **Private material:** keep credentials, personal data, machine-specific configuration, migration inventories containing sensitive details and proprietary Forge research out of this repository. Public implementation does not authorize disclosure of those materials.
- If intellectual-property protection is a goal, keep the relevant R&D private until reviewed. Maintain dated design records, experiment logs, dependency and license inventories, and clean-room notes where appropriate. **Obtain professional IP review before public disclosure of any design for which patent protection is being considered.** This applies to Part III of this document as well.
- A public SDK and a reproducible benchmark could later encourage adoption without disclosing private Forge research.
- No license has been chosen. Until one is added, all rights are reserved.

Aurelia is a candidate for a differentiated product category, not a proven commercial outcome. Validate demand, retention, workflow gains, accessibility, deployment cost and trust before making market or valuation claims. The flagship goal is to redesign everyday human–AI interaction, not only to recreate a fictional interface.

---

# Appendices

## A. Open decisions

| # | Decision | Current default |
|---|---|---|
| A.1 | Gaze engagement: hold-to-engage or always-on | Hold-to-engage, with always-on as a setting |
| A.2 | Sensor tier for the first build | Tier 1 webcams, to prove the arbiter; upgrade after measurement |
| A.3 | Precision goal: screen region, UI control, or exact point | UI control, achieved by snapping; region-level with tier 1 |
| A.4 | Whether confirm warps the OS cursor to the target | On for desktop apps; off in games |
| A.5 | Prior-art review for gaze pointing and instant panels | Not yet done; required before any novelty claim |
| A.6 | Whether tier 2 analysis may ever be pre-computed | No; only on lock or request |
| A.7 | License | None chosen |

## B. Change log

| Date | Change |
|---|---|
| 13 Dec 2026 | Master Blueprint expanded with Sections 11–18 (strategy, feasibility, research, benchmark, roadmap) |
| 13 Dec 2026 | Unified Ecosystem Consolidation Plan v1.0 approved as direction |
| 15 Dec 2026 | All three documents merged into this Unified Master Blueprint (v2.0) |
| 15 Dec 2026 | Added Part III: unified focus pointer, eye tracking, multi-camera handoff, lock-on engine, instant analysis panels, coordination view |
| 15 Dec 2026 | Added gaze and panel entries to the Wire Bus, module layout, feasibility table, privacy controls, research pillars, benchmark and roadmap |
| 15 Dec 2026 | Renamed remaining "Netrunner" identifiers to Aurelia; applied the corrected scheduling requirements throughout |
| 16 Dec 2026 | Reconciled the council-reviewed Windows roadmap: added release gates, made Aurelia the sole approval and dispatch authority, strengthened stale-context and retry rules, and recorded the owner's public-core decision |
