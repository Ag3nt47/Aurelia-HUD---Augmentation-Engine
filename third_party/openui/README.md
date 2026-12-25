# OpenUI

- Origin: https://github.com/thesysdev/openui
- Commit: `10e7c709c56425341a3282514c44bc8997c6b161`
- License: MIT, Copyright (c) 2011-2024 Thesys Inc. (`LICENSE` in this folder, word for word)

## What Aurelia took

`aurelia/openui/` is a Python port, with changes, of OpenUI Lang: a small language in which a model
writes a user interface that can be shown while it is still being written. It was written from
`spec/language.md` and `spec/prompt.md` and from the sources in `packages/lang-core/src` and
`packages/py-server`. No JavaScript is included and nothing of OpenUI is run or loaded.

| Here | There |
|---|---|
| `lexer.py`, `statements.py`, `expressions.py`, `nodes.py`, `parser.py`, `materialize.py`, `checks.py`, `catalog.py` | `parser/` |
| `merge.py`, `serialize.py`, `rules.py` | `parser/` (merge, serialize, validation) |
| `evaluator.py`, `builtins.py`, `values.py`, `runtime.py` | `runtime/`, `parser/builtins.ts` |
| `prompt.py`, `prompt_text.py` | `parser/prompt.ts`, whose text is used word for word |

`limits.py`, `patterns.py`, `library.py` and `scene.py` are Aurelia's own.

`tests/fixtures/openui/1.0` holds OpenUI's conformance cases as they are, and
`tests/fixtures/openui/prompt` the prompts its Python server is tested against, with the license beside them.

## What is different

- Everything has a limit (length, depth, number of values, evaluation steps, tool calls), because the
  program comes from a model. What passes a limit is left out and reported with the code `limit`.
- Tools are plain Python functions called one after the other. There is no MCP client, and nothing
  opens an address: `@OpenUrl` is only an event for the host.
- `pattern` rules run on a small matcher of their own that cannot be slowed down by a clever pattern.
- `StreamParser` can hold back unfinished words, mark gaps in lists and end a statement whose bracket
  was forgotten. `system_prompt` can teach queries alone. All of this is off unless asked for.
- Telemetry, React data sources, component ids for the browser and the cloud configuration are not ported.
