# Aurelia HUD — Augmentation Engine

> **The spatial intelligence layer for human–AI computing.**
> A desktop overlay and live context engine for Windows (macOS support planned later).
> Think of an Iron Man–style HUD laid over your normal desktop, with a JARVIS-style co-pilot behind it.

**Status: pre-alpha / design stage.** This repository holds the blueprint and roadmap. No code has shipped yet. Everything below describes what Aurelia is meant to do. The [Roadmap](#roadmap) section says what gets built first.

---

## What it is

Aurelia adds a layer on top of Windows; it doesn't replace it. The goal is to make an ordinary desktop context-aware: Aurelia understands what you point at, builds small task-specific interfaces around it, and lets AI agents help, but only with your permission.

The core idea is a **semantic pointer**. The reticle doesn't just know *where* you are pointing. It works out *what* the object is, what you can do with it, and which agent can help.

Aurelia HUD is a Python + PySide6 app for **Windows 10/11** that runs in the background from login. Windows is the primary platform. macOS is a secondary target for after the Windows version is stable, so the code keeps OS-specific parts behind adapters. It draws a transparent overlay that you can click straight through, and it adds three things to your desktop:

1. **Adaptive Targeting Reticle.** A reticle follows your pointer and uses spring-animated brackets to lock onto whatever you hover: text, links, images, or UI controls. Each lock gets a small entity tag (`[TXT]`, `[URL]`, `[EVT]`, `[LOC]`, `[CNT]`, `[SEC]`).
2. **Context & Action Engine.** Aurelia scans the active window (an email, a document, a web page) for things you can act on, such as dates, addresses, people, phones and links. It shows one-click **Calendar**, **Map** and **Contact** panels side by side.
3. **Bidirectional Wire Bus.** A local, permission-scoped API lets local LLMs (Ollama) and multi-agent systems (Consilium AI, AngeronaSuite, Project Cicero) *read* screen context and *drive* the HUD: point the reticle at things, spawn cards, and walk you through workflows step by step.

## Example: an appointment email

You open this email:

> *"Hi Luke, confirming our Thursday, Dec 17 sync at 14:30 with Marcus Vance (marcus.vance@example.com | 719-555-0194) at 415 S Sahwatch St, Colorado Springs, CO. Bring your laptop."*

Aurelia brackets the date `[EVT]`, the address `[LOC]` and the person `[CNT]` in amber, right on top of the email. It then opens three panels along the edge of the screen:

| Panel | What it shows | Actions |
|---|---|---|
| `[CALENDAR WIRE]` | Sync w/ Marcus Vance · Thu Dec 17, 14:30–15:30 · conflict check | **+ Add event** (native calendar or `.ics`) |
| `[MAP WIRE]` | 415 S Sahwatch St · mini map and route ETA | **Open route** · **Copy address** |
| `[CONTACT WIRE]` | Marcus Vance · email · phone | **+ Save contact** (OS contacts or vCard) |

**Execute all** runs all three actions with one click and folds the panels back into the reticle.

## Reticle states

| State | Trigger | Behaviour |
|---|---|---|
| Roaming | Pointer moving | Minimal crosshair follows the pointer |
| Target lock | ~120–200 ms dwell | Brackets spring to the element's bounds and show a tag |
| Peek | ~300–500 ms dwell or modifier key | Translucent drawer slides open with a link preview or text actions (Copy, Summarize, Explain, Broadcast to Hive) |
| Window scan | Hotkey, focus change, or agent command | Scans the whole window in one pass and opens the action panels |

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│ Layer 1  HUD Overlay (PySide6)                               │
│          transparent, always-on-top, click-through, multi-   │
│          monitor; input enabled only over active cards       │
├──────────────────────────────────────────────────────────────┤
│ Layer 2  Perception Engine                                   │
│          Accessibility wire: Windows UI Automation / macOS AX │
│          Vision wire: screen capture + local OCR fallback    │
├──────────────────────────────────────────────────────────────┤
│ Layer 3  Wire Bus                                            │
│          local IPC (named pipes / Unix sockets) + optional   │
│          authenticated LAN bridge, capability tokens         │
├──────────────────────────────────────────────────────────────┤
│ Layer 4  Entity & Action Router                              │
│          regex/parsers for URLs, dates, addresses, emails,   │
│          phones + optional local LLM extraction (Ollama)     │
│          → pluggable action executors                        │
└──────────────────────────────────────────────────────────────┘
```

### Wire Bus contract (draft)

**Streams** (what agents can read; each needs a scope):

| Topic | Payload |
|---|---|
| `hud.pointer.target` | Hovered element bounds, app name, UI role, text snippet or URL |
| `hud.window.entities` | JSON of events, locations, contacts and links found in the focused window |
| `hud.selection.capture` | Explicit text or region snapshots (dwell, hotkey or voice) |

**Commands** (what agents can drive):

| Command | Effect |
|---|---|
| `hud.reticle.lock(bbox, label, color)` | Point the reticle at a region on screen |
| `hud.card.spawn(card_payload)` | Show a card (AI summary, diff, security alert) near the cursor |
| `hud.guidance.step(workflow_steps)` | Walk the user through a UI flow (STEP 1/4, 2/4 …) |
| `hud.action.execute(wire_id, payload)` | Run a Calendar, Map, Contact or Clipboard action, after a permission check |

Capability scopes: `READ_HOVER`, `READ_WINDOW`, `SPAWN_OVERLAY`, `EXECUTE_OS_ACTION`. Agents get only the scopes you grant them. Any OS action needs your confirmation unless you have explicitly allow-listed it.

### Ecosystem roles

Aurelia is the perception and presentation layer. Connected tools run as separate programs, so one failing can't take the others down.

```
Human ⇄ Aurelia HUD ⇄ Wire Bus (permissions) ⇄ agents + OS adapters
```

| System | Role |
|---|---|
| **Aurelia HUD** | Eyes and interface: perception, presentation, guidance |
| **Consilium AI** | Brain: multi-agent reasoning, deliberation, task routing |
| **AngeronaSuite** | Security: link and system telemetry, risk signals |
| **Daedalus AI Engineering Suite** | Engineering: development and debugging workflows |
| **Daedalus Forge** | Private research and experiments |
| **Ollama** | Local model inference |
| **Wire Bus** | Nervous system: typed events, proposals, permissions |

## Privacy & safety

A tool that reads your screen and accepts commands from other programs needs firm limits. These are design requirements, not extras:

- **Local-first.** Screen content never leaves the machine unless you send it somewhere yourself, for example with "Broadcast to Hive".
- **Blocklists.** Aurelia ignores password managers, banking apps, private browser windows and any app you add to the list.
- **Instant kill switch.** A global hotkey pauses all perception and the bus at once.
- **Scoped agent trust.** Every bus client authenticates and receives the smallest set of capabilities it needs. LAN access is off by default.
- **Treat screen text as untrusted.** Text Aurelia captures from the screen is data. It never becomes instructions for a connected agent without your confirmation, which guards against prompt injection from web pages and emails.
- **Visible indicator.** The HUD always shows when it is capturing.
- **Propose, then approve, then execute.** Agents can only *propose* actions. Each proposal is bound to the requesting agent, the target app, the payload and an expiry time. Aurelia re-checks the context before running it and asks for explicit approval for anything consequential: writes, sending data off the machine, or system changes.
- **Honest batch actions.** "Execute all" lists every effect before it runs and reports any partial failures.
- **Safe previews.** Link previews run sandboxed, with no automatic downloads and no reuse of your signed-in browser sessions by default.
- **Minimal retention.** Logs are redacted and kept short. Every decision is audited and every permission can be revoked.
- **No uncontrolled system changes.** Aurelia never changes firewall rules or kills processes on its own.

## Engineering principles

- **Normal priority by default.** No real-time scheduling, forced CPU pinning or memory locking. Only specific render threads get elevated, and only after profiling shows they need it. Resource budgets, backpressure and graceful degradation keep the desktop responsive.
- **Frame budgets, not "zero latency".** 60 FPS leaves 16.7 ms per frame and 120 FPS leaves 8.3 ms. Rendering, accessibility queries, OCR and inference run separately. Stale work gets cancelled, and the UI thread never waits on an agent.
- **Know the OS limits.** UI Automation can't see every surface. OCR fills gaps where it's allowed. The native cursor stays available, and Aurelia backs off safely on games, protected windows, remote desktops and elevated (admin) processes.
- **Fail small.** OCR, model inference and integrations run in restartable workers with watchdogs, bounded queues and structured crash logs. A failed wire must never crash the overlay or block normal input.
- **Prototype in Python first.** PySide6 stays for the prototype. Rust or C++ only comes in where profiling proves it's needed.
- **Test the awkward cases.** Mixed DPI, multi-monitor coordinates, sleep/wake, revoked permissions and accessibility regressions.

## Platform requirements

Windows 10/11 is the primary target. The macOS column shows the planned equivalents for a later port.

| | Windows 10/11 (primary) | macOS 13+ (later) |
|---|---|---|
| Overlay | Qt frameless + `WS_EX_TRANSPARENT` / layered window | Qt frameless + `NSWindow.ignoresMouseEvents` |
| Accessibility | UI Automation (`comtypes` / `uiautomation`) | AXUIElement (`pyobjc`), needs **Accessibility** permission |
| Screen capture | `mss` / Windows Graphics Capture | ScreenCaptureKit, needs **Screen Recording** permission |
| OCR | Windows.Media.Ocr or PaddleOCR / RapidOCR | Apple Vision (`VNRecognizeTextRequest`) |
| Auto-start | Task Scheduler (OnLogon) or Startup registry key | User LaunchAgent (`RunAtLoad`, `KeepAlive`) |
| IPC | Named pipes | Unix domain sockets |

Python 3.11+ and PySide6 6.6+ are expected.

## Planned repository layout

```
aurelia-hud/
├── core/          engine.py, wire_bus.py, hive_bridge.py, entity_parser.py, config.py
├── startup/       windows_autostart.py (macos_autostart.py later)
├── wires/         base.py, accessibility_wire.py, ocr_vision_wire.py,
│                  calendar_wire.py, map_wire.py, contact_wire.py
├── ui/            overlay_window.py, reticle_renderer.py, link_peek_card.py, context_cluster.py
├── extensions/    future modules: voice, telemetry, recall memory, 3D sandbox, protocol macros
└── main.py        daemon entry point, wire registry, tray UI
```

## Roadmap

Windows comes first. Durations are rough estimates, not commitments.

| Phase | Deliverables | Done when |
|---|---|---|
| **0 — Spikes** (1–2 wks) | Prove the risky parts on Windows | Click-through overlay, UI Automation hit-test at the cursor, and OCR on a region each work in a throwaway script |
| **1 — Core** (2–4 wks) | Overlay, reticle, tray app, Task Scheduler auto-start, watchdog, emergency pause | Normal input is never disturbed; rendering stays stable |
| **2 — Perception** (4–8 wks) | UI Automation adapter, OCR fallback, semantic target schema, DPI handling | Accuracy and latency measured on Chrome, Edge, Firefox and Outlook |
| **3 — Context** (4–8 wks) | Calendar, Map and Contact cluster, declarative cards, Link Peek | Extraction validated; every action shows a safe preview first |
| **4 — Wire** (4–8 wks) | Versioned IPC, scoped permissions, Consilium and Angerona bridges, developer SDK | Passes the authorisation and failure tests |
| **5 — macOS port** | AX, ScreenCaptureKit, Vision, LaunchAgent adapters | Phases 1–3 work on a signed, notarised macOS build |
| **6 — Intelligence** (2–4 mo) | Opt-in memory, predictive suggestions, full-duplex voice, trusted peer handoff | Privacy and recovery verified |
| **7 — Research** (ongoing) | ASIB, semantic fusion, dynamic interface generation, comparative studies | Published task definitions, harness and results |
| **Later** | AngeronaSuite threat overlay, protocol macros, holographic widgets | See the design doc, section 10 |

**First demonstrator:** keep it narrow. Hover over an appointment in an ordinary email, detect the entities, show three context cards, let you approve the calendar entry, and show an agent's explanation without switching apps.

## Visual language

Translucent obsidian panels `rgba(10,14,20,0.86)` · cyan `#00F0FF` for neutral locks and previews · amber `#FFB000` for actionable entities · crimson `#FF2A55` for threats · JetBrains Mono / Fira Code headers · chamfered corners, light scanlines, spring-damped motion. Panels flip at screen edges and stack so they never cover the text they came from.

## Research pillars

Beyond the product, Aurelia has five research directions. The first two come first, because their effect on everyday use can be measured. Decorative widgets and raw feature count come later.

1. **Semantic Cursor Engine** *(priority)*: Treat a hovered object as a typed target with its role, bounds, source app, text or URL, confidence, provenance, timestamp, available actions and privacy class. Merge accessibility and OCR evidence, settle conflicts between them, and drop stale targets when the window changes.
2. **Dynamic Contextual Interfaces** *(priority)*: Build short-lived, task-specific interfaces from the entities found. A paper gets citation tools, a code block gets debugging cards, an appointment gets calendar, map and contact panes. Agents describe cards with validated declarative components; they never ship executable UI code.
3. **Universal Agent Interaction Protocol**: Grow the Wire Bus into a versioned SDK with capability negotiation, typed events and commands, request IDs, error contracts, deadlines and revocable scopes.
4. **Predictive Intent Engine** *(experimental)*: Learn repeated workflows locally from opt-in signals and suggest likely next steps with a confidence level. You can correct, disable and delete what it learns. A prediction never counts as permission to act.
5. **Distributed Semantic Workspace**: Share selected context between trusted devices through explicit pairing, encrypted transport and per-device permissions. Raw screen contents are never broadcast by default.

## Benchmark (ASIB)

The **Aurelia Semantic Interaction Benchmark** will test whether Aurelia actually makes people faster. All numbers below are **targets, not results**.

| Metric | Target |
|---|---|
| Frame time at 120 FPS | ≤ 8.33 ms |
| Recognising a cached target | < 50 ms |
| Accuracy on supported targets | > 95% |
| Idle CPU | < 1–2% on defined reference hardware |
| Idle memory, excluding models | < 250 MB |
| Time to complete workflows | > 30% faster than baseline |
| App switches | > 50% fewer than baseline |
| Unauthorised actions | 0 in the security test suite |
| Continuous stability | 168 hours |

The method: fixed hardware, OS versions and refresh rates; median and p95/p99 latency; detection precision and recall; and counterbalanced tasks compared with a normal desktop (appointments, research, coding). Tests also cover revoked permissions, adversarial on-screen instructions, stale targets, disconnected agents and heavy load. Passing the security suite doesn't prove the system is secure.

## Related projects

Other projects to compare against. These come from a preliminary review and haven't been independently checked. Check the current code, license and terms before reusing anything.

| Project | Overlap |
|---|---|
| [Clicky](https://github.com/farzaa/clicky) | AI cursor companion and visual guidance |
| [Waey](https://github.com/khaled-dragon/Waey) | Screen-aware overlay and guided workflows |
| [AIPointer](https://github.com/gonemedia/aipointer) | Contextual AI cursor help |
| [Microsoft UFO](https://github.com/microsoft/UFO) | Multi-agent OS interaction and accessibility |
| [Screenpipe](https://github.com/screenpipe/screenpipe) | Desktop perception, context capture, memory |
| [Agent S](https://github.com/simular-ai/Agent-S) | Computer-use agent workflows |
| [IRIS](https://github.com/vincenzo-afk/IRIS) | Screen awareness, voice, automation |
| [Nova](https://github.com/renil-edu/Nova) | Animated cursor and contextual memory |

What should set Aurelia apart is the combination: a semantic reticle, parallel context cards, two-way HUD control and agent interoperability. No exclusivity is claimed until a broader review has been done.

## Contributing

This project is early. Please open an issue to discuss an idea before sending a large PR.

## License

No license has been chosen yet. Until one is added, all rights are reserved.
