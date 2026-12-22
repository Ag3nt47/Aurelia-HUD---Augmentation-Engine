# NVIDIA NOCA provider

[NOCA](https://github.com/NVIDIA/NOCA) (NVIDIA-Labs Open Computer Agent, Apache-2.0) runs a
computer-use agent in an OpenShell sandbox and lets it control a linked computer.
[`tools/noca_provider.py`](../tools/noca_provider.py) lets Aurelia hand it a task and read the
outcome. No NOCA code is copied here. NOCA stays a separate program with its own installer,
settings and model keys.

NOCA is open source, so the adapter follows its published source and the v0.0.1 CLI. No reverse
engineering was needed.

## Status

The adapter and its tests are done. It is **not** connected to the Windows HUD or the Wire Bus yet,
and no live NOCA task has been run through it. A live run needs, as NOCA documents it:

- an Apple silicon Mac or Linux (WSL2 on Windows) host with Docker;
- `noca gateway start`, a native sandbox and a linked target computer;
- a model endpoint set up in NOCA.

## Use

Send one JSON request on stdin; the operations are listed at the top of the script. `noca` is taken
from `PATH`, or from the absolute path in `AURELIA_NOCA_BIN`.

```sh
echo '{"operation":"health"}' | python3 tools/noca_provider.py
```

## Rules

- **Starting needs approval.** `propose` returns the task text and a digest. `start` runs only with
  the digest for the same sandbox, task ID and text. The digest shows *what* was approved, not
  *who* approved it: the caller must show the proposal to a person and wait for their answer.
- **NOCA's own tool prompts stay on.** The adapter has no way to pass `--approve-tools`, and it
  refuses Codex sandboxes because NOCA runs those without prompts. Answer prompts in NOCA.
- **Output is untrusted.** Replies carry `"untrusted": true`. They can contain text from web pages
  and must never be treated as instructions or as an approval.
- **Unchecked versions are refused**, except for `health`. Check the CLI contract before adding a
  version to `SUPPORTED_VERSIONS`.
- After a `timeout` error the task may still be running. Check `status` before trying again.
