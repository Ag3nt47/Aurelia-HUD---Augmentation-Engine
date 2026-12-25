# NOCA

- Origin: https://github.com/NVIDIA/NOCA
- Commit: `0807956d52a0da2664259973ceb5d1e9122dd00f`
- License: Apache-2.0, Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES (`LICENSE` and `NOTICE` in this folder, word for word)

## What Aurelia took

`aurelia/_vendor/noca/` holds the Python source of NOCA's three controllers (`computer_controller`,
`browser_controller`, `terminal_controller`) and what they share (`http_auth`, `service_transport.py`,
`service_child_env.py`). **No file was changed.** The `.license` files beside the sources are NOCA's own.

Left out: the agent harness, the OpenShell sandbox setup, the web interface, tests, documentation, the
`legacy` folder, start scripts and the packaging recipe. No model weights are part of NOCA.

## How Aurelia runs it

NOCA serves the controllers over HTTPS on ports 8000 to 8002. Aurelia opens no port: each controller
runs in a child process of its own (`aurelia/control/host.py`), is called through a private pipe, and
is started with an environment from which anything that looks like a secret was removed.

The rules about what may be done, the approvals, the log of actions and the check that a task is
done (`aurelia/control`) follow NOCA's design and are Aurelia's own code.
