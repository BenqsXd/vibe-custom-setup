# Setup

Written for an LLM agent to execute on a Windows machine. Work phase by phase.
Each phase ends with a check; stop and report if a check fails instead of
pushing on. Never skip a phase, never reorder them, never improvise a shortcut.

Hard rules for the agent:

- **Never read, print, or write `~/.vibe/.env`.** It holds the API key. Ask the
  human to put the key there themselves. You may check that the file exists.
- **Never copy certificates between machines.** `make_certs.py` mints a fresh CA
  and leaf per machine. A CA key that travelled is no longer a secret.
- **Never run the elevated phase for the human.** PowerShell `Start-Process
  -Verb RunAs`, `certutil -addstore`, and edits to the hosts file need an
  administrator and a human decision. Print the command, ask them to run it, wait
  for confirmation.
- **Never commit or paste a key, a `ca.key`, a `leaf.key`, or a `.env`.** The
  `.gitignore` already blocks them; do not undo that.
- Nothing reaches `api.mistral.ai` while the hosts entry exists and the proxy is
  stopped. Do not leave the machine in that state: the last phase either starts
  the proxy or runs `rollback.cmd`.

## Phase 0 — inventory

Run and record:

```bash
python --version                  # 3.11 or newer
git --version
where vibe                        # optional; the CLI is not required for Desktop
```

Windows only. Cloud sync folders are fine; elevated file access is not needed
outside the two commands in Phase 2.

Expected: Python 3.11+, Git for Windows present, `~/.vibe` exists (Vibe has been
run and signed in at least once). If `~/.vibe` is missing, stop: install Vibe
Desktop and sign in first.

Check the two paths you will write into:

```bash
ls ~/.vibe/config.toml ~/.vibe/AGENTS.md 2>/dev/null; ls ~/.vibe/.env | sed 's/.*/env present/'
```

## Phase 1 — install files and merge config

```bash
cd <this repo>
python tools/install.py --dry-run
```

Read the dry run. It must list: config blocks to add, `subagent-models` plugin
copy, `apikey-mitm` mod copy, certificate mint, agent generation, and the
`AGENTS.md` pointer. If `config.toml` already holds all 2 providers and 22 models,
the first line says so and nothing is appended — that is correct on a re-run.

Then:

```bash
python tools/install.py
```

What it does, in order:

1. Backs up `config.toml` to `config.toml.bak-kit-<timestamp>`.
2. Appends the provider and model blocks from `config/models.fragment.toml` whose
   identity is not already present. Existing blocks are never edited.
3. Copies `plugin/subagent-models/` into `~/.vibe/plugins/subagent-models/` and
   `mod/apikey-mitm/` into `~/.vibe/apikey-mitm/` (use `--force` to replace).
4. Mints `~/.vibe/apikey-mitm/certs/` (ca.crt, ca.key, leaf.key, leaf.crt,
   chain.pem) with `make_certs.py`, using Git's openssl.
5. Runs `gen_agents.py`, writing one `spawn-<alias>-<level>.toml` per combination
   into `~/.vibe/agents/` and refreshing the skill's `MATRIX.md`.
6. Appends the subagent-model pointer to `~/.vibe/AGENTS.md` once.

Check:

```bash
python -c "import tomllib;d=tomllib.load(open(r'C:/Users/<user>/.vibe/config.toml','rb'));print(len(d['models']),len(d['providers']))"
ls ~/.vibe/apikey-mitm/certs
ls ~/.vibe/agents | grep -c '^spawn-'
```

Expected: `21 2`, five files in `certs`, 36 agent files.

## Phase 2 — machine trust and hosts (human, elevated)

Print this for the human and wait:

```text
Run in an elevated shell:
  C:\Users\<user>\.vibe\apikey-mitm\apply.cmd
```

It installs `certs/ca.crt` into the machine root store and appends

Or let the human double-click `mod/desktop-launchers/1 - INSTALL once (admin).cmd`
from the repo: it elevates itself and calls the same script.
`127.0.0.1 api.mistral.ai` to `C:\Windows\System32\drivers\etc\hosts`. Both are
machine-wide. Tell them plainly:

> This makes the machine trust a local CA and points `api.mistral.ai` at
> 127.0.0.1. If the proxy is not running, nothing on this machine can reach
> `api.mistral.ai`. Undo at any time with `rollback.cmd` from the same elevated
> shell.

Check after they confirm:

```bash
findstr /C:"api.mistral.ai" C:\Windows\System32\drivers\etc\hosts
```

Expected: `127.0.0.1 api.mistral.ai`.

## Phase 3 — API key (human)

Ask the human to append the line themselves:

```text
MISTRAL_API_KEY=sk-...
```

to `C:\Users\<user>\.vibe\.env`. Do not read the file after that. Verify only
that it exists and is non-empty:

```bash
python -c "from pathlib import Path;p=Path.home()/'.vibe'/'.env';print(p.exists(), p.stat().st_size if p.exists() else 0)"
```

Expected: `True` and a size above 20.

## Phase 4 — start the proxy

```bash
python "%USERPROFILE%\.vibe\apikey-mitm\proxy.py"
```

It must stay running for every `api-*` model. It prints one line with the key
The human can start it by double-clicking `mod/desktop-launchers/2 - START api
billing.cmd` and stop it with `3 - STOP api billing.cmd`.
fingerprint, never the key. Health check from another shell:

```bash
python -c "import ssl,urllib.request;c=ssl.create_default_context(cafile=str(__import__('pathlib').Path.home()/'.vibe/apikey-mitm/certs/ca.crt'));print(urllib.request.urlopen('https://api.mistral.ai/__proxy/health',context=c,timeout=5).read())"
```

Expected: `b'{"proxy":"ok"}\n'`.

To keep it running across logins, add a Task Scheduler entry at logon with the
same command, working directory `C:\Users\<user>\.vibe\apikey-mitm`.

## Phase 5 — restart and verify

Restart Vibe Desktop. Sessions pin their model list when they start, and the
catalogue snapshot is read by the app, so a restart is the only reliable way to
see the new models.

```bash
cd <this repo>
python tools/verify.py
```

Every line must read `PASS`. The script checks: config parses, both providers
exist, the `x-vibe-billing` marker is on `mistral-apikey`, 22 model blocks with
`max_context_length` pinned and `auto_compact_threshold` at
`cap - 24000` (¾ of the cap below 75k), the plugin files, that the skill
still states the inherit-by-default rule, that `AGENTS.md` points at the skill,
36 valid agent files whose `active_model` names a configured alias, the hosts
entry, the CA in the root store, `.env` presence, and the proxy health endpoint
through the minted CA.

Smoke test in Vibe, in a **new** session:

1. The model menu lists `GLM 5.4 (API key)`, `GLM 5.3 (API key)`,
   `GLM 5.3 Flash (API key)`, `Mistral Small 4 (API key)`, `Codestral (API key)`.
   `GLM 5.4 (Mistral Hosted)` must not be offered: the included tier refuses
   `zai-glm-5-4` with `This model is not available in your subscription tier`.
2. A subagent can take another model: ask for
   `spawn-api-glm-5-4-max`, and confirm the child's answer while the session runs
   on a different model.

If the CLI is installed, the same checks run headless:

```bash
vibe -p "say ok" --max-turns 1 --model api-small --output text
vibe -p "Spawn a subagent named g1 with config_name spawn-api-glm-5-4-max and message 'Reply with exactly: PONG'. Wait, then print its reply." --max-turns 8 --output text
```

Expected: `ok`, then `PONG`.

## Phase 6 — rollback

Reverse order, and report each step:

```text
Elevated: C:\Users\<user>\.vibe\apikey-mitm\rollback.cmd
```

removes the CA and the hosts entry. Then delete the `mistral-apikey` provider and
the `api-*` model blocks from `config.toml` (or restore
`config.toml.bak-kit-<timestamp>`), delete `~/.vibe/agents/spawn-*.toml`, remove
`~/.vibe/plugins/subagent-models`, and remove the pointer paragraph from
`~/.vibe/AGENTS.md`. Restart Vibe Desktop.

## Notes for repeat installs and other machines

- One machine, one CA. Never reuse `certs/` from another machine, never store it
  in the repo, never put it in a chat.
- If `config.toml` is shared or restored from a backup made before this kit, run
  `tools/install.py` again: it appends only what is missing.
- After adding, removing, or re-levelling a model, regenerate:
  `python ~/.vibe/plugins/subagent-models/scripts/gen_agents.py --matrix ~/.vibe/plugins/subagent-models/skills/subagent-models/MATRIX.md`
- The threshold rule comes from Vibe itself, not from taste: a value above
  `max_context_length - 24000` is clamped with the warning
  `auto_compact_threshold ... is too high for max_context_length ...`,
  and tiny windows use ¾ of the cap instead (`32768` allows at most `24576`).
- macOS/Linux: `proxy.py`, `make_certs.py`, `relay.py`, the plugin and
  `gen_agents.py` are stdlib-only Python and run there. Phases 2 and 6 are
  Windows-specific; the equivalents are installing `ca.crt` into the system trust
  store and one line in `/etc/hosts`, both elevated. Everything else is
  unchanged.
