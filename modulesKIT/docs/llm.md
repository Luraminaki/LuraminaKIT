# llm

Chat completions via a locally-running OpenAI-compatible completion server —
[llama.cpp](https://github.com/ggml-org/llama.cpp)'s own `llama-server` is the
intended target, but anything speaking the same `/v1/chat/completions` shape
(Ollama, LM Studio, vLLM) works with zero code changes here, since this module
never embeds an inference engine itself. Swapping which model answers is
entirely that server's own concern — e.g. restarting `llama-server` with a
different `-m <path-to-gguf>` — this module just talks to whatever's currently
listening at its configured `base_url`.

- **Launcher**: `main_llm.py`
- **Default port**: `8003`
- **`auto_start`: `false`** by default (`modulesKIT/config.json`) — unlike
  `anyquotes`/`tb1`, this module is genuinely heavy *by proxy*: it doesn't run
  a model itself, but it's useless without a completion server that does, and
  that server can easily need a real GPU/lots of RAM. `python run.py` skips it
  unless you flip that flag; it still runs fine started directly
  (`python main_llm.py`) once a completion server is actually up. See
  `run.py`'s own docs for the `auto_start` mechanism generally.
- **Config** (`modulesKIT/config.json`, under `modules.llm.data`): validated at
  startup by `llm_client.LlmSettings`. `config.json`'s `data` values are strings,
  so numbers are written as strings (`"512"`) and converted; a value of the wrong
  type or out of range stops the module at startup with the reason in
  `logs/main_llm.log`, instead of being silently replaced by a default.

  | Key | Type | Default | Allowed | Meaning |
  |---|---|---|---|---|
  | `base_url` | string | `http://127.0.0.1:8080` | | Where the completion server's OpenAI-compatible API lives (`llama-server`'s own default). |
  | `model` | string | `local-model` | | Sent in the request body; largely cosmetic for a server that only ever serves one model at a time (as `llama-server` is), but some backends use it for routing. |
  | `system_prompt` | string | `You are a helpful assistant.` | | System message sent before every prompt. |
  | `max_tokens` | integer | `512` | > 0 | Maximum length of a reply, in tokens. |
  | `temperature` | number | `0.7` | 0 to 2 | Sampling temperature. |
  | `timeout` | number (seconds) | `60` | > 0 and <= 115 | How long the module waits for the completion server's reply. |

  About `timeout`: generation is inherently slower than every other route in
  this repo, especially on weaker hardware — raise it in `config.json` if 60 s
  isn't enough for your setup, rather than in code. The `/chat` route advertises
  `timeout + 5` seconds to LuraminaKIT (see `contractsKIT.RouteDescriptor.timeout`,
  per route, at most 120 s — hence the 115 s ceiling), so when the server is too
  slow the module's own "no reply within N s" message reaches the user, rather
  than the bot giving up at the same moment.

## Routes / Discord commands

| Discord command | Route | Params |
|---|---|---|
| `!llm.chat` | `GET /api/llm/chat` | `prompt` (free text, required) |

`prompt` is genuinely free text — everything typed after the command name is
sent as one message, not just the first word (`command_dispatch._match_params`
specifically supports this: a command's *last* declared param absorbs every
remaining typed word, rejoined with spaces, rather than only the next one).

## Example

Needs a real completion server already running and reachable at the
configured `base_url` — this module has nothing to serve on its own:

```bash
python main_llm.py
curl "http://127.0.0.1:8003/api/llm/chat?prompt=hello"
```

Failures come back as readable `StandardResponse.fail(...)` messages, not raw
exceptions (see `api_views.LlmView.chat`): an unreachable server ("Can't reach
the completion server at ... -- is it running?"), no reply within `timeout`,
or a reply without usable content.

The module's HTTP session to the completion server is closed when the module
shuts down.

## See also

- [`../HOWTO.md`](../HOWTO.md) — `anyquotes` is the reference implementation
  walked through there for building a new module from scratch; this module
  follows the same shape (`llm_client.py` for domain logic, `api_views.py` for
  the FastAPI route, kept separate per that HOWTO's own convention).
- `data/llm/command_help.json` — this module's `/help` wording, editable
  without touching Python (see `../HOWTO.md`'s step on `command_help.json`).
