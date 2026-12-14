# Aurelia — Unified Personal Intelligence Platform

*One intelligence. Every application. Every device.*

## Approved development direction

Windows is Aurelia’s only active delivery platform. Focus HUD implementation, packaging, and acceptance tests on Windows. Begin macOS and Linux port work after the Windows baseline is stable.

Build the Aurelia HUD augmentation engine, then audit and progressively ingest the existing standalone JARVIS application. Aurelia becomes the single personal assistant identity and primary interface. The roadmap describes planned capabilities. The concept video remains a scripted mockup.

## Implementation and migration gates

1. Prove overlay, accessibility hit testing and OCR; implement the reticle, watchdog, kill switch and resource budgets.
2. Build contextual action cards, Link Peek, semantic perception and the permission-scoped Wire Bus.
3. Inventory JARVIS source, dependencies, licenses, settings, data stores, models, tests and implemented versus unfinished capabilities. Record feature parity and migration risks. Keep a verified backup and tagged recovery baseline.
4. Establish a temporary adapter to JARVIS using versioned, authenticated contracts and least-privilege scopes.
5. Incrementally migrate verified reusable capabilities (voice, assistant logic, memory, automation and model adapters where present). Replace duplicates with native Aurelia interfaces; migrate data with consent, encryption, validation and rollback. Do not copy secrets or private source into this public showcase.
6. Validate regression tests, feature parity, data integrity, performance, security and rollback. Only after acceptance, retire the standalone installation and archive its original repository and Git history; do not permanently delete it.
7. Expand the unified companion, mission control, predictive assistance and research capabilities.
8. Integrate independent specialized providers: Consilium for multi-agent deliberation, Angerona for defensive diagnostics, Daedalus for engineering, and other authorized providers through Wire Bus adapters. Provider failures must not disable Aurelia.
9. After the Windows baseline is stable, plan and verify the deferred macOS and Linux ports. Evaluate authenticated, opt-in cross-device handoff as part of that work.
10. Benchmark, optimize and investigate novel semantic interaction methods.

## Planned subsystem architecture

| Subsystem | Responsibility |
|---|---|
| CORE | Lifecycle, service registry, supervision |
| HUD | Semantic cursor and contextual cards |
| VISION | Accessibility, OCR and environmental awareness |
| VOICE | Wake word, full-duplex conversation, interruption handling |
| CORTEX | Intent, reasoning and predictive assistance |
| RECALL | Encrypted local memory with user-controlled retention |
| WIRE | Typed agent event and command protocol |
| NEXUS | Authenticated cross-device coordination |
| SENTINEL | System health and defensive telemetry |
| PROTOCOL | Reversible, permission-scoped workflows |
| HOLO | Interactive desktop-rendered spatial graphics |
| COMMAND | Mission tracking and agent delegation |
| GENESIS | Sandboxed capability proposals, testing and approved deployment |
| RECOVERY | Crash isolation, independent restart and rollback |
| LAB | Experiments and reproducible benchmarks |

## Sixteen companion capabilities

Persistent voice and personality; environmental awareness; proactive notifications; spatial workspaces; long-term memory; AI delegation; named protocols; predictive workspace intelligence; system diagnostics; multimodal interaction (voice, cursor, keyboard, optional gaze and gesture); cross-device coordination; dynamic contextual tool generation; mission management; a structured digital twin of the workspace; controlled self-improvement; and configurable autonomy.

Operating modes: Dormant, HUD, Companion, Intelligence, Command, Research and Focus. Autonomy levels: dormant, observer, advisor, assistant, allow-listed operator and approved mission coordinator. No mode bypasses trust boundaries. Consequential actions require approval unless narrowly pre-authorized; destructive or sensitive operations retain explicit gates. Screen content is untrusted data, not agent instructions.

## Research pillars and proposed benchmarks

- Semantic Cursor Engine: resolve targets into typed semantic objects and actionable relationships.
- Dynamic Contextual Interface Generation: compose temporary, schema-validated task-specific tools.
- Universal Agent Interaction Protocol: versioned, documented scoped SDK.
- Predictive Intent Engine: opt-in local workflow learning and suggestion ranking.
- Distributed Semantic Workspace: authorized context handoff across devices.

Proposed Aurelia Semantic Interaction Benchmark (ASIB) targets, not measured results: 60 FPS at 16.67 ms or 120 FPS at 8.33 ms per frame; cached recognition under 50 ms; over 95% accuracy on supported targets; idle CPU under 1–2% and memory under 250 MB excluding models on documented reference hardware; over 30% workflow time reduction and 50% fewer application switches versus baseline; zero unauthorized actions in the security suite; 168-hour stability run; over 95% parity on defined cross-platform core tests. Report hardware, workloads, distributions, failures and reproducibility. Avoid real-time scheduling, blanket elevation and memory locking by default. Separate rendering from inference and isolate services. No claim of universal application coverage, zero latency or proven world-first novelty.

## Branding and release governance

The canonical project emblem is [media/aurelia-icon.svg](../media/aurelia-icon.svg). Use it for README branding and future tray, executable, installer and app assets; derive size-specific platform icons when packaging exists.

Public repository: showcase, approved documentation, concept media and public releases. Recommended private core repository: implementation, migration internals and proprietary research. Do not publish private code, credentials, logs or user data. No license change is implied.

Milestones: 0.x augmentation engine; 1.0 contextual desktop intelligence; 2.0 unified assistant following JARVIS migration; 3.0 distributed intelligence; 4.0 predictive permission-controlled autonomy; 5.0 adaptive computing environment. These are conceptual milestones, not release dates.
