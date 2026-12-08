# Model routing data

Source: AA Intelligence Index and Mistral API list prices (€ per 1M tokens,
blended 3:1 input/output) captured 2026-12-08. Prices describe API-key billing
(`api-*` aliases); the `mistral` provider entries bill included Vibe usage
instead, where this per-token price does not apply.

## 1. Raw intelligence

AA Intelligence Index, higher is better.

| Model | AA index |
| --- | --- |
| GLM-5.4 (max) | 42 |
| DeepSeek V4.1 Flash 1017 (max) | 32 |
| GLM 5.3 (max) | 32 |
| GLM 5.3 Flash (max) | 28 |
| Mistral Large 4 | 25 |
| Magistral Medium 1.2 | 12 (est.) |
| Magistral Small 1 | 8 (est.) |
| Ministral 3 14B | 6 |
| Mistral Small 4 (reasoning) | 4 |

Ministral 3 8B/3B and Mistral 7B (a 2023 model) have no current AA score; they
sit at or below the bottom of this list. Mistral Large 3, Mistral Medium 3.5,
Codestral and Voxtral Small are not scored in this snapshot.

## 2. By API cost

`Input / Cached input / Output`, € per 1M tokens, and the blended 3:1 rate.

| Model | Input / Cached / Output | Blended (3:1) |
| --- | --- | --- |
| Ministral 3 3B | 0.085 / – / 0.085 | €0.085 |
| Ministral 3 8B | 0.1275 / – / 0.1275 | €0.128 |
| Ministral 3 14B | 0.17 / – / 0.17 | €0.170 |
| Mistral 7B | 0.20 / – / 0.20 | €0.200 |
| GLM 5.3 Flash | 0.1275 / 0.0255 / 0.425 | €0.202 |
| Mistral Small 4 | 0.1275 / – / 0.51 | €0.223 |
| DeepSeek V4.1 Flash 1017 | 0.255 / 0.00595 / 1.02 | €0.446 |
| Magistral Small | 0.44 / – / 1.31 | €0.658 |
| Mistral Large 4 | 0.595 / 0.0595 / 1.785 | €0.893 |
| GLM-5.4 | 1.19 / 0.221 / 3.74 | €1.828 |
| GLM 5.3 | 1.19 / 0.119 / 3.74 | €1.828 |
| Magistral Medium | 1.75 / – / 4.38 | €2.408 |

DeepSeek V4.1 Flash's very cheap cached input (€0.00595/M) makes it cheaper than
its blended rate suggests for cache-heavy agent workloads.

## 3. Value: index points per €1 blended

| Model | Index pts per € |
| --- | --- |
| GLM 5.3 Flash | 138.7 |
| DeepSeek V4.1 Flash 1017 | 71.7 |
| Ministral 3 14B | 35.3 |
| Mistral Large 4 | 28.0 |
| GLM-5.4 | 23.0 |
| Mistral Small 4 | 17.9 |
| GLM 5.3 | 17.5 |
| Magistral Small | 12.2 |
| Magistral Medium | 5.0 |

## Takeaways

- GLM-5.4 strictly dominates GLM 5.3: +10 index points at the exact same price.
  No reason to pick GLM 5.3 unless its lower cached-input rate (€0.119 vs €0.221)
  matters.
- GLM 5.3 Flash stays the value king (138.7 pts/€, ~2x DeepSeek's value), and
  DeepSeek V4.1 Flash is the cheapest per euro in the top tier.
- Magistral Medium is the worst buy on the list: most expensive output
  (€4.38/M) with only 12 index points. Both Magistrals are legacy reasoning
  models, deprecated in favour of the `reasoning_effort` parameter on newer
  models — avoid them for new work.
- For maximum raw intelligence GLM-5.4 (42) is ahead of everything else here.

## How this maps to our config

`config_name` is what `agents.spawn` takes; the alias is what `/model` and
`--model` take. See `MATRIX.md` for the full generated list.

GLM 5.4 has no hosted alias: the included tier refuses `zai-glm-5-4` with
`This model is not available in your subscription tier` (`tier_not_allowed`,
code 1910), and the model catalogue does not list it. Only `api-glm-5-4` exists.

| Our alias | config_name prefix | AA index | Blended € | Notes |
| --- | --- | --- | --- | --- |
| `api-glm-5-4` | `spawn-api-glm-5-4-*` | 42 | 1.828 | same model, API-key billing |
| `api-deepseek` | `spawn-api-deepseek-*` | 32 | 0.446 | 1M ctx, levels none/low/high/max, cheapest top-tier |
| `api-glm-5-3` | `spawn-api-glm-5-3-*` | 32 | 1.828 | dominated by GLM-5.4 except cached input €0.119 |
| `api-glm-5-3-flash` | `spawn-api-glm-5-3-flash-*` | 28 | 0.202 | best value 138.7 pts/€, 1M ctx, vision |
| `api-large` | `spawn-api-large-*` | 25 | 0.893 | 1M ctx, levels low/medium/high |
| `ministral-14b-2512` | `spawn-ministral-14b-2512-default` | 6 | 0.170 | cheap bulk, 256k ctx |
| `ministral-8b-2512` | `spawn-ministral-8b-2512-default` | unscored | 0.128 | cheap bulk |
| `ministral-3b-2512` | `spawn-ministral-3b-2512-default` | unscored | 0.085 | cheapest, 128k ctx |
| `mistral-small-2603` | `spawn-mistral-small-2603-default` | 4 | 0.223 | |
| `api-small` | `spawn-api-small-default` | 4 | 0.223 | |
| `mistral-large-2512` | `spawn-mistral-large-2512-default` | – | – | not in this snapshot |
| `api-medium` | `spawn-api-medium-*` | – | – | not in this snapshot |
| `deepseek-v4-1-flash-1017` | `spawn-deepseek-v4-1-flash-1017-*` | 32 | 0.446 | included-usage twin of `api-deepseek` |
| `mistral-large-4-0` | `spawn-mistral-large-4-0-default` | 25 | 0.893 | catalog entry, included usage |
| `mistral-medium-latest` | `spawn-mistral-medium-latest-default` | – | – | catalog entry |
| `zai-glm-5-3` | `spawn-zai-glm-5-3-default` | 32 | 1.828 | catalog entry |
| `zai-glm-5-3-flash` | `spawn-zai-glm-5-3-flash-default` | 28 | 0.202 | catalog entry |
| `zai-glm-5-3-flash-vibe-free` | `spawn-zai-glm-5-3-flash-vibe-free-default` | 28 | – | needs a higher plan |
| `codestral-2508` | `spawn-codestral-2508-default` | – | – | FIM/code |
| `api-codestral` | `spawn-api-codestral-default` | – | – | FIM/code |
| `voxtral-small-2507` | `spawn-voxtral-small-2507-default` | – | – | 32k ctx, speech-oriented |
