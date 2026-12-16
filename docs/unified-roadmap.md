# Aurelia — Unified Personal Intelligence Platform

*One intelligence. Every application. Every device.*

> **The full specification is the [Aurelia Unified Master Blueprint](aurelia-unified-master-blueprint.md).** This page is the short roadmap summary. Where the two differ, the blueprint governs.

The [Aurelia execution roadmap](aurelia-execution-roadmap.md) records current evidence and the acceptance gates for promoting work. Its gate numbers are intentionally separate from the conceptual implementation phases below.

## Approved development direction

Build the Windows-first Aurelia HUD augmentation engine, then audit and progressively ingest the existing standalone JARVIS application. Aurelia becomes the single personal assistant identity and primary interface. This is a roadmap, not a claim of implemented capabilities. The concept video remains a scripted mockup.

## Implementation and migration gates

1. Prove overlay, accessibility hit testing, OCR and a single-webcam gaze-region test; implement the reticle, watchdog, kill switch and resource budgets.
2. Build the focus pointer and lock-on engine (mouse first), contextual action cards, Link Peek, semantic perception and the permission-scoped Wire Bus.
3. Build instant analysis panels: a pre-built panel pool, layered fill (cached, fast local, deep streaming), background pre-analysis, panel lifecycle and the coordination view.
4. Add gaze input: one camera with calibration and hold-to-engage, then multi-camera arbitration, shared screen space and cross-machine handoff. Looking never executes an action; camera frames stay local.
5. Inventory JARVIS source, dependencies, licenses, settings, data stores, models, tests and implemented versus unfinished capabilities. Record feature parity and migration risks. Keep a verified backup and tagged recovery baseline.
6. Establish a temporary adapter to JARVIS using versioned, authenticated contracts and least-privilege scopes.
7. Incrementally migrate verified reusable capabilities (voice, assistant logic, memory, automation and model adapters where present). Replace duplicates with native Aurelia interfaces; migrate data with consent, encryption, validation and rollback. Do not copy secrets or private source into this public showcase.
8. Validate regression tests, feature parity, data integrity, performance, security and rollback. Only after acceptance, retire the standalone installation and archive its original repository and Git history; do not permanently delete it.
9. Expand the unified companion, mission control, predictive assistance and research capabilities.
10. Integrate independent specialized providers: Consilium for multi-agent deliberation, Angerona for defensive diagnostics, Daedalus for engineering, and other authorized providers through Wire Bus adapters. Provider failures must not disable Aurelia.
11. Port stable core capabilities to macOS and enable authenticated, opt-in cross-device handoff.
12. Benchmark, optimize and investigate novel semantic interaction methods.

## Focus, gaze and instant analysis

Added 15 December 2026. Detail is in Part III of the blueprint.

| Capability | Summary |
|---|---|
| Unified focus pointer | Mouse and gaze feed one focus point; the mouse takes over instantly, gaze resumes when the mouse is quiet |
| Multi-camera eye tracking | One camera per monitor, all running; a gaze arbiter selects the best one each frame, so handoff has no switching delay |
| Shared screen space | One calibration maps every camera, monitor and participating machine into the same coordinates |
| Lock-on engine | Fixation detection, snap to the nearest target, sticky lock, separate confirm action |
| Instant analysis panels | Pre-built panel pool, three-tier layered fill, background pre-analysis of visible targets |
| Coordination view | Live agent strip, per-panel attribution, proposals queue |
| Sensor tiers | Webcams first; infrared tracker bars or eye-tracking glasses as drop-in upgrades |

## Planned subsystem architecture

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

## Sixteen companion capabilities

Persistent voice and personality; environmental awareness; proactive notifications; spatial workspaces; long-term memory; AI delegation; named protocols; predictive workspace intelligence; system diagnostics; multimodal interaction (voice, cursor, keyboard, gaze and optional gesture); cross-device coordination; dynamic contextual tool generation; mission management; a structured digital twin of the workspace; controlled self-improvement; and configurable autonomy.

Operating modes: Dormant, HUD, Companion, Intelligence, Command, Research and Focus. Autonomy levels: dormant, observer, advisor, assistant, allow-listed operator and approved mission coordinator. No mode bypasses trust boundaries. Consequential actions require approval unless narrowly pre-authorized; destructive or sensitive operations retain explicit gates. Screen content is untrusted data, not agent instructions.

## Research pillars and proposed benchmarks

- Semantic Cursor Engine: resolve targets into typed semantic objects and actionable relationships.
- Dynamic Contextual Interface Generation: compose temporary, schema-validated task-specific tools.
- Universal Agent Interaction Protocol: versioned, documented scoped SDK.
- Predictive Intent Engine: opt-in local workflow learning and suggestion ranking.
- Distributed Semantic Workspace: authorized context handoff across devices.
- Multimodal Focus Fusion: mouse, gaze and later voice combined into one focus signal, with snap-to-target and multi-sensor arbitration.

Proposed Aurelia Semantic Interaction Benchmark (ASIB) targets, not measured results: 60 FPS at 16.67 ms or 120 FPS at 8.33 ms per frame; cached recognition under 50 ms; over 95% accuracy on supported targets; idle CPU under 1–2% and memory under 250 MB excluding models on documented reference hardware; over 30% workflow time reduction and 50% fewer application switches versus baseline; zero unauthorized actions in the security suite; 168-hour stability run; over 95% parity on defined cross-platform core tests. Proposed focus and panel targets: panel first paint within one display frame of a lock; fast local fill under 300 ms at the median; camera handoff within one tracker frame; zero activations from looking alone. Report hardware, workloads, distributions, failures and reproducibility. Avoid real-time scheduling, blanket elevation and memory locking by default. Separate rendering from inference and isolate services. No claim of universal application coverage, zero latency or proven world-first novelty.

## Branding and release governance

The canonical project emblem is [media/aurelia-icon.svg](../media/aurelia-icon.svg). Use it for README branding and future tray, executable, installer and app assets; derive size-specific platform icons when packaging exists.

Public repository: approved documentation, the Aurelia core, concept media and public releases. Keep credentials, personal data, machine-specific configuration, sensitive migration inventories and proprietary Forge research private. No license change is implied.

Milestones: 0.x augmentation engine; 1.0 contextual desktop intelligence; 2.0 unified assistant following JARVIS migration; 3.0 distributed intelligence; 4.0 predictive permission-controlled autonomy; 5.0 adaptive computing environment. These are conceptual milestones, not release dates.
