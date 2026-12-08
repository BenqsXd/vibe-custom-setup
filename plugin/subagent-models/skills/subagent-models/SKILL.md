---
name: subagent-models
description: Spawn a Vibe subagent on a different model or thinking level than the session, when the session is told which, or told to choose. Default is the session's own model and effort. Use when a task needs a second model (cheap bulk work, a stronger reasoner, a long-context reader), or when the user asks for a subagent on model X at effort Y.
user-invocable: true
---

# Subagents on another model and effort

## Default: inherit the session

Unless the session is told otherwise, a subagent runs on **the model and the
thinking level the session itself is using**. That is the plain spawn:

```text
tools.agents.spawn({
  name: "helper",
  instructions: "<what the child is for, since it does not get yours>",
  message: "<the task>"
})
```

No `config_name`, so the child gets the session's model entry as-is: same model,
same effort, same provider, same context window. Do not reach for a `spawn-*`
config name by habit, and do not price-shop on your own initiative.

## Two cases where the model or effort differs

1. **The session is told a specific model and effort.** The user names a model,
   an effort, or both ("spawn it on GLM 5.4 at max", "use the cheap model for
   this"), or the task prompt carries that instruction. Honour it exactly, using
   the matching `config_name` from `MATRIX.md`.
2. **The session is asked to choose for itself.** Only when the user says so —
   "pick the model yourself", "choose what fits", "use whatever is cheapest that
   works". Then decide, and decide from evidence, not from vibe.

What "choose for itself" means: weigh the difficulty of the task against cost,
cost per unit of performance, and raw intelligence, using `ROUTING.md` — index
points per € for value, the blended and output prices for cost, the AA index for
intelligence. A hard refactor or an ambiguous bug hunt justifies the intelligence
premium; mechanical extraction over many files does not. Say which model and
effort you picked and why, in one line, before the child's result.

Never invent a combination: if the model and effort asked for is absent from
`MATRIX.md`, the spawn fails with `subagent_type_not_found`. Regenerate first.

## Choosing, when told to choose

`ROUTING.md` holds the numbers: AA Intelligence Index, € per 1M tokens (input /
cached / output, plus the blended 3:1 rate), index points per €, and the
takeaways. `MATRIX.md` holds every generated `config_name`.

Starting points, for case 2 only:

| Task | config_name | Why |
| --- | --- | --- |
| Hard reasoning, refactor, architecture, review | `spawn-api-glm-5-4-max` | AA 42, highest on the list; same price as GLM 5.3 |
| Bulk mechanical work, many small files, extraction | `spawn-api-glm-5-3-flash-high` | 138.7 pts/€, 1M ctx, vision — best value |
| Long-context reading over a whole repo or big logs | `spawn-api-deepseek-high` | 1M ctx, AA 32, cheapest top-tier, cache-cheap at €0.00595/M |
| Cheap triage where quality barely matters | `spawn-ministral-3b-2512-default` | €0.085 blended, 128k ctx |
| Included usage, no API billing | `spawn-mistral-large-4-0-default` | strongest model the included tier serves; GLM 5.4 is not offered there |

Rules that come straight from the data:

- GLM 5.3 is dominated by GLM 5.4 (+10 index points, same €1.828 blended). Use
  GLM 5.3 only when its lower cached-input rate (€0.119 vs €0.221) pays off.
- Both Magistrals are legacy reasoning models, deprecated in favour of
  `reasoning_effort` on newer models. Do not route new work to them.
- Mistral Small 4 and both Ministrals score low (4, 6, unscored). Send them work
  where a wrong answer is cheap to detect.
- A high effort level multiplies output tokens, and output is the expensive side
  of every row in `ROUTING.md` (GLM-5.4: €3.74/M out vs €1.19/M in). Reserve
  `max` for work that needs it; `low` or `high` is usually enough for bulk.

## Spawn with a chosen configuration

Use the config name as `config_name`, and write the task as if the child sees
nothing of this conversation:

```text
tools.agents.spawn({
  name: "bulk-scan",
  config_name: "spawn-api-glm-5-4-max",
  message: "Read C:/repo/src and list every file that calls fetch() — paths only."
})
```

Then `tools.agents.wait` for the result. The child's own instructions are the
generic subagent prompt generated into its file; they say to do the task, report
the result, and touch nothing else.

## Regenerate after a model change

Adding, removing, or re-leveling a model in `~/.vibe/config.toml` leaves the
generated files stale. Regenerate:

```bash
python "C:/Users/ben4i/.vibe/plugins/subagent-models/scripts/gen_agents.py" \
  --matrix "C:/Users/ben4i/.vibe/plugins/subagent-models/skills/subagent-models/MATRIX.md"
```

Options: `--config` (default `~/.vibe/config.toml`), `--out` (default
`~/.vibe/agents`), `--prefix` (default `spawn`), `--dry-run`.

Ownership: the script owns every `spawn-*.toml` in `~/.vibe/agents`. Files with
another prefix are untouched; deleting a model from the config leaves its old
files behind, so prune by hand (`spawn-*` that `MATRIX.md` no longer lists).

## Limits

- The model list is discovered at session start. A newly generated file is
  usable in the next session, not the running one.
- The child's provider endpoint and credentials always come from the session's
  `[[providers]]`; the agent file only names the provider, model, and effort.
- A subagent cannot change its own model or effort mid-run, and `agents.spawn`
  cannot override them per call.
- `api-*` aliases bill the Mistral API key through the MITM proxy; catalog models
  bill included Vibe usage. Pick accordingly.
- GLM 5.4 exists only as `api-glm-5-4`. The included tier refuses `zai-glm-5-4`
  with `This model is not available in your subscription tier`, so the kit ships
  no hosted alias for it. If the catalogue starts listing it, a hosted entry
  appears by itself.
- Prices in `ROUTING.md` are Mistral API list prices, so they describe the
  `api-*` route only; included-usage models cost nothing per token.
