# NVIDIA NOCA provider

[NOCA](https://github.com/NVIDIA/NOCA) (NVIDIA-Labs Open Computer Agent, Apache-2.0) runs a
computer-use agent in an OpenShell sandbox and lets it control a linked computer.
[`aurelia.providers.noca`](../aurelia/providers/noca.py) lets Aurelia hand it a task, read the
outcome and optionally show that outcome on the local HUD through the permission-scoped Wire Bus.
[`tools/noca_provider.py`](../tools/noca_provider.py) is the source-tree entry point. The CLI itself
stays a separate program with its own installer, settings and model keys. Aurelia's separately
documented controller host vendors selected Apache-2.0 NOCA controller sources under
[`aurelia/_vendor/noca`](../aurelia/_vendor/noca); the CLI adapter does not add to or modify them.

The adapter follows NOCA's published source and the v0.0.1/v0.0.2 CLI contracts. REA also inspected
NVIDIA's shipped v0.0.2 macOS x86_64 CLI without running it. The release archive matched NVIDIA's
published SHA-256 (`89b1b19a1484e812b833444983aa469becf9576ee87cedad56168e3a3b7ba318`),
and the extracted CLI was
`94c77f7963763e44cc6ba04724e71be616aed3d5bf5dd9325f8d791d739ab3ec`. Its embedded Go record
identifies `github.com/NVIDIA/NOCA` v0.0.2, Go 1.26.12, and 68 declared dependencies. Static
hardening inspection found PIE enabled and executable-stack permission disabled; it also found no
Mach-O code-signature load command. These observations verify the inspected artifact and build
declarations, not runtime behavior or dependency authenticity.

## Status

The adapter is an installable Aurelia command and can publish read-only task updates to the HUD.
No live NOCA task has been run through it. A live run needs, as NOCA documents it:

- an Apple silicon Mac or Linux (WSL2 on Windows) host with Docker;
- `noca gateway start`, a native sandbox and a linked target computer;
- a model endpoint set up in NOCA.

## Use

Send one JSON request on stdin; the operations are listed at the top of the script. `noca` is taken
from `PATH`, or from the absolute path in `AURELIA_NOCA_BIN`.

```sh
echo '{"operation":"health"}' | python3 tools/noca_provider.py
```

After installing Aurelia, use `aurelia-noca` in the same way. Add `--hud` to publish the reply as
a read-only `steps` scene. The Wire Bus does not approve or execute the task; an offline HUD is
reported beside the JSON result without changing whether the NOCA operation succeeded.

## Rules

- **Starting needs approval.** `propose` returns the task text and a digest. `start` runs only with
  the digest for the same sandbox, task ID and text. The digest shows *what* was approved, not
  *who* approved it: the caller must show the proposal to a person and wait for their answer.
- **NOCA's own tool prompts stay on.** The adapter has no way to pass `--approve-tools`, and it
  refuses Codex sandboxes because NOCA runs those without prompts. Answer prompts in NOCA.
- **Output is untrusted.** Replies carry `"untrusted": true`. They can contain text from web pages
  and must never be treated as instructions or as an approval.
- **Output is bounded while the child is running.** Aurelia stops NOCA if standard output exceeds
  1 MiB or diagnostic output exceeds 64 KiB; it does not collect an unlimited child reply first.
- **Unchecked versions are refused**, except for `health`. v0.0.1 and v0.0.2 are checked; inspect
  the published CLI contract and shipped artifact before adding another version to
  `SUPPORTED_VERSIONS`.
- After a `timeout` error the task may still be running. Check `status` before trying again.
