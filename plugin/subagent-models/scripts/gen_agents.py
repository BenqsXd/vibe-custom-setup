#!/usr/bin/env python
"""Generate one Vibe subagent per (model alias, thinking level) of a config.

Vibe picks a subagent's model from its agent file (`active_model` plus a
`[[models]]` entry of that file, which carries the thinking level), not from the
spawn call. So this writes one agent file per combination into the user agents
folder, and a markdown matrix the skill reads.

    python gen_agents.py                    # ~/.vibe/config.toml -> ~/.vibe/agents
    python gen_agents.py --config X --out Y --prefix spawn
    python gen_agents.py --dry-run
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path

INSTRUCTIONS = """\
You are a subagent. You work on the single task your first message gives you and
nothing else.

- Do the task with your tools. Do not ask for confirmation, do not describe what
  you would do, do not wait for input.
- Read before you write. Change as little as the task needs.
- Work inside the working directory. Never touch files the task does not name.
- Finish with a short answer, in plain prose, that carries the result the parent
  asked for: the finding, the path, the diff summary, or the failure and its
  exact error. The parent cannot see your tool calls, only your final message.
"""

PASSTHROUGH = (
    "temperature",
    "supports_images",
    "max_context_length",
    "auto_compact_threshold",
)


def load_models(config_path: Path) -> list[dict]:
    with config_path.open("rb") as handle:
        config = tomllib.load(handle)
    models = config.get("models") or []
    if not models:
        raise SystemExit(f"{config_path}: no [[models]] entries")
    return models


def levels_for(model: dict) -> list[str | None]:
    levels = model.get("thinking_levels")
    if levels:
        return list(levels)
    if model.get("thinking"):
        return [model["thinking"]]
    return [None]


def toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def render(model: dict, level: str | None) -> tuple[str, str]:
    alias = model.get("alias") or model["name"]
    label = model.get("display_name") or model["name"]
    suffix = level or "default"
    provider = model.get("provider", "mistral")
    lines = [
        'agent_type = "subagent"',
        f"display_name = {toml_value(label + ' [' + suffix + ']')}",
        f"description = {toml_value('Subagent on model ' + alias + ' at thinking ' + suffix + ' (provider ' + provider + ').')}",
        f"active_model = {toml_value(alias)}",
        "",
        "instructions = '''" + INSTRUCTIONS + "'''",
        "",
        "[[models]]",
        f"name = {toml_value(model['name'])}",
        f"provider = {toml_value(provider)}",
        f"alias = {toml_value(alias)}",
    ]
    if level:
        lines.append(f"thinking = {toml_value(level)}")
        levels = model.get("thinking_levels")
        if levels:
            lines.append("thinking_levels = [" + ", ".join(toml_value(x) for x in levels) + "]")
    for key in PASSTHROUGH:
        if model.get(key) is not None:
            lines.append(f"{key} = {toml_value(model[key])}")
    lines.append("")
    return "\n".join(lines), f"{alias}-{suffix}"


def main(argv: list[str] | None = None) -> int:
    default_home = Path.home() / ".vibe"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(default_home / "config.toml"))
    parser.add_argument("--out", default=str(default_home / "agents"))
    parser.add_argument("--prefix", default="spawn")
    parser.add_argument("--matrix", default=None, help="markdown matrix path")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    config_path = Path(args.config).expanduser()
    out_dir = Path(args.out).expanduser()
    models = load_models(config_path)

    written: list[tuple[str, str, str | None]] = []
    for model in models:
        alias = model.get("alias") or model["name"]
        for level in levels_for(model):
            text, slug = render(model, level)
            name = f"{args.prefix}-{slug}.toml"
            written.append((name, alias, level))
            if args.dry_run:
                continue
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / name).write_text(text, encoding="utf-8", newline="\n")

    matrix_path = Path(args.matrix).expanduser() if args.matrix else None
    if matrix_path and not args.dry_run:
        rows = ["| config_name | model alias | thinking |", "| --- | --- | --- |"]
        for name, alias, level in written:
            rows.append(f"| `{name[:-5]}` | `{alias}` | {level or 'default'} |")
        matrix_path.parent.mkdir(parents=True, exist_ok=True)
        matrix_path.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")

    print(f"{len(written)} agent files" + (" (dry run)" if args.dry_run else f" in {out_dir}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
