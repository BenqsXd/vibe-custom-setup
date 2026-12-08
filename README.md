# vibe-custom-setup

Private kit for a modded Mistral Vibe Desktop install. Three parts, installed
independently but designed to work together:

1. **`mod/apikey-mitm`** — per-request API-key billing. Keeps the real origin
   `api.mistral.ai` and intercepts it locally (hosts entry + a trusted CA), so
   requests marked `x-vibe-billing: apikey` are authorised with your Mistral API
   key and bill that plan, while everything else (sign-in, model catalogue,
   connectors, included usage) passes through untouched.
   `mod/apikey-relay` is the older loopback-relay variant, kept for reference;
   it kills the model catalogue, see its README.
2. **`config/models.fragment.toml`** — 2 providers and 22 model entries. Pins
   every model's `max_context_length` to the served cap and
   `auto_compact_threshold` to the highest value Vibe accepts for that window
   (`cap - 24000`, or ¾ of the cap below 75k). DeepSeek V4.1 Flash is 1048576
   context with a 1024576 compaction threshold. Adds GLM 5.4, the `api-*` API-key
   twins, and pins the five catalogue-served models explicitly.
3. **`plugin/subagent-models`** — spawn subagents on a different model or
   thinking level than the session. `agents.spawn` has no model argument, so the
   plugin generates one agent file per (model alias × thinking level) into
   `~/.vibe/agents/`, each selected by `config_name`. Default remains the
   session's own model and effort; `ROUTING.md` carries AA index, price and value
   tables for when a session is told to choose.

## Layout

```text
mod/apikey-mitm/       proxy.py, make_certs.py, apply.cmd, rollback.cmd
mod/desktop-launchers/ four .cmd files: install, start, stop, remove
mod/apikey-relay/      relay.py, relay.cmd  (reference only)
config/                models.fragment.toml, AGENTS.md
plugin/subagent-models/  plugin.json, skills/, scripts/gen_agents.py
tools/install.py       merges config, copies plugin and mod, mints certs, generates agents
tools/verify.py        read-only check of the whole install
SETUP.md               step-by-step install an LLM can follow
```

## Install

```bash
python tools/install.py            # or --dry-run first
```

Then, manually and in this order:

1. Put `MISTRAL_API_KEY=sk-...` in `~/.vibe/.env` yourself. Never paste a key
   into a chat, an issue, or a commit.
2. In an elevated shell: `~/.vibe/apikey-mitm/apply.cmd` — installs
   `certs/ca.crt` into the machine root store and adds
   `127.0.0.1 api.mistral.ai` to the hosts file.
3. `python "%USERPROFILE%\.vibe\apikey-mitm\proxy.py"` — keep it running for
   every `api-*` model.
4. Restart Vibe Desktop, then `python tools/verify.py`.

Or skip steps 2 and 3 by double-clicking `mod/desktop-launchers/1 - INSTALL once
(admin).cmd` and then `2 - START api billing.cmd`; they wrap the same scripts and
handle the UAC prompt themselves.

`SETUP.md` has the same steps with expected output, failure branches, and
rollback, written for an agent to execute.

## Security

- `certs/ca.key` is a machine-wide capability: whoever reads it can impersonate
  any site this machine trusts. It is generated per machine by `make_certs.py`
  and never committed (`.gitignore` blocks `certs/`).
- While the hosts entry exists and the proxy is stopped, nothing on the machine
  can reach `api.mistral.ai` — sign-in, Le Chat, updates all fail. Recovery is
  `rollback.cmd`, or start the proxy.
- `proxy.py` never prints key material; it reads the key from `~/.vibe/.env` and
  reports only a fingerprint.
- MCP server paths, project folders, and the API key differ per machine: they are
  not in this repo on purpose. The fragment carries only providers and models.

## Known limits

- GLM 5.4 is API-key only. `zai-glm-5-4` on the included tier answers
  `This model is not available in your subscription tier` (`tier_not_allowed`,
  code 1910), and the model catalogue does not list it, so this kit ships no
  hosted GLM 5.4 entry. If the catalogue starts listing it, that entry appears by
  itself; do not hand-add a hosted one.
- The API-key route needs budget on the key. With none, even
  `mistral-small-latest` answers `You need a subscription to access this API.`
  (`billing_no_api_budget_configured`, code 2314).
- A provider that sets `api_key_env_var` authorises every one of its models with
  that key. `mistral-apikey` sets it on purpose; a hosted route must leave it unset
  so Vibe uses the sign-in credential instead.

## Requirements

Windows 10/11, Python 3.11+, Git for Windows (its `openssl.exe` is what
`make_certs.py` uses), Vibe Desktop installed and signed in.
