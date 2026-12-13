<p align="center"><img src="media/aurelia-intro.svg" width="960" alt="AURELIA — Unified Personal Intelligence Platform. One intelligence. Every application. Every device."></p>

# Aurelia — Unified Personal Intelligence Platform

**HUD · Augmentation Engine**

*One intelligence. Every application. Every device.*

> A Windows-first spatial intelligence layer and future unified personal AI companion, with macOS support planned after the core stabilizes.
> Aurelia will progressively absorb the existing JARVIS application into a single modular intelligence platform.

**Status: pre-alpha / design stage.** This repository holds the blueprint and roadmap. No code has shipped yet. Everything below describes what Aurelia is meant to do. The [Roadmap](#roadmap) section says what gets built first.

## Unified vision and JARVIS ingestion

Aurelia HUD is the first subsystem of the larger Aurelia platform. The approved direction is to build the augmentation engine first, audit the existing JARVIS application, bridge it temporarily, migrate verified reusable capabilities, then retire the standalone installation only after feature parity, security validation, data migration and rollback tests. Preserve the original repository and Git history as an archive. No JARVIS source has been migrated as part of this documentation update.

Consilium AI, AngeronaSuite and Daedalus remain independent specialized providers connected through scoped Wire Bus interfaces. Future capabilities include natural voice, encrypted local memory, proactive assistance, mission management, named operational protocols, multimodal interaction, cross-device coordination and controlled self-improvement.

See the [Unified development and JARVIS ingestion roadmap](docs/unified-roadmap.md) for the fifteen planned subsystems, sixteen companion capabilities, five research pillars, operating modes, autonomy levels, benchmark targets and migration acceptance gates.

## Concept demo

[![Aurelia HUD concept demo: animated mockup of the reticle, Link Peek, window scan, Wire Bus and approval flow](media/aurelia-concept-demo.gif)](media/aurelia-concept-demo.mp4)

**This is a concept mockup, not footage of working software.** It is a scripted animation that shows the planned behaviour: the targeting reticle, Link Peek, the window scan with Calendar, Map and Contact panels, the Wire Bus, and the propose, approve, execute trust model. Watch the [full-quality MP4](media/aurelia-concept-demo.mp4) (63 s). The animation source is in [`tools/concept-demo/`](tools/concept-demo/).

---

## What it is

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

## Privacy & safety

A tool that reads your screen and accepts commands from other programs needs firm limits. These are design requirements, not extras:

- **Local-first.** Screen content never leaves the machine unless you send it somewhere yourself, for example with "Broadcast to Hive".
- **Blocklists.** Aurelia ignores password managers, banking apps, private browser windows and any app you add to the list.
- **Instant kill switch.** A global hotkey pauses all perception and the bus at once.
- **Scoped agent trust.** Every bus client authenticates and receives the smallest set of capabilities it needs. LAN access is off by default.
- **Treat screen text as untrusted.** Text Aurelia captures from the screen is data. It never becomes instructions for a connected agent without your confirmation, which guards against prompt injection from web pages and emails.
- **Visible indicator.** The HUD always shows when it is capturing.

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

| Phase | Goal | Done when |
|---|---|---|
| **0 — Spikes** | Prove the risky parts on Windows | Click-through overlay, UI Automation hit-test at the cursor, and OCR on a region each work in a throwaway script |
| **1 — Overlay + reticle** | Windows tray app, Task Scheduler auto-start, animated reticle | Reticle runs at 60 FPS with low CPU; auto-start and the kill switch work |
| **2 — Hover perception** | Snap to text and links via UI Automation, with OCR fallback | Locks onto links in Chrome, Edge, Firefox and Outlook |
| **3 — Window scan + action cluster** | Entity extraction plus Calendar, Map and Contact panels | The appointment-email demo works end to end |
| **4 — Link Peek** | Preview drawer for hovered URLs | Title, domain and summary shown without switching tabs |
| **5 — Wire Bus** | Local IPC with scoped tokens; Consilium AI and Ollama clients | An agent can read `hud.window.entities` and spawn a card |
| **6 — JARVIS audit and bridge** | Inventory existing capabilities and establish a temporary adapter | Verified backup, feature inventory and scoped bridge tests |
| **7 — JARVIS ingestion** | Migrate reusable capabilities into Aurelia modules | Feature parity, migration integrity, security and rollback pass |
| **8 — Consolidation** | Retire standalone JARVIS and expand companion capabilities | Acceptance gates pass; original repository archived |
| **9 — macOS port and ecosystem** | Stable OS adapters, specialized providers and cross-device handoff | Signed, notarized macOS core and authenticated integration tests |
| **10 — Research and optimization** | Semantic cursor, dynamic interfaces, predictive intent and benchmarking | Reproducible results against documented baselines |

## Visual language

The canonical Aurelia project icon is the [cyan intelligence core emblem](media/aurelia-icon.svg). Future app, tray and installer packaging should use platform-appropriate derivatives of this asset.

Translucent obsidian panels `rgba(10,14,20,0.86)` · cyan `#00F0FF` for neutral locks and previews · amber `#FFB000` for actionable entities · crimson `#FF2A55` for threats · JetBrains Mono / Fira Code headers · chamfered corners, light scanlines, spring-damped motion. Panels flip at screen edges and stack so they never cover the text they came from.

## Contributing

This project is early. Please open an issue to discuss an idea before sending a large PR.

## License

No license has been chosen yet. Until one is added, all rights are reserved.
