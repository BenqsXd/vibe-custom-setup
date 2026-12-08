#!/usr/bin/env python
"""Install this kit into a Vibe home directory.

Idempotent: it appends only the provider and model blocks whose identity is not
already in config.toml, copies the plugin and the mod only where they are
missing (use --force to replace), mints the interception certificates when the
folder has none, and regenerates the subagent files.

    python tools/install.py --dry-run     # show what would change
    python tools/install.py
    python tools/install.py --force       # replace existing plugin and mod copies

It never touches ~/.vibe/.env, never prints a key, and never runs the elevated
step: installing the CA and editing the hosts file stay manual, because both are
machine-wide and reversible only by an administrator.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FRAGMENT = REPO / "config" / "models.fragment.toml"
PLUGIN = REPO / "plugin" / "subagent-models"
MOD = REPO / "mod" / "apikey-mitm"
AGENTS_MARKER = "subagent-models:subagent-models"
HEADER_RE = re.compile(r"^\[\[?[\w.\-]+\]\]?\s*(#.*)?$")
BLOCK_HEADERS = ("[[providers]]", "[[models]]")


def vibe_home() -> Path:
    return Path(os.environ.get("VIBE_HOME") or Path.home() / ".vibe").expanduser()


def split_blocks(text: str) -> list[tuple[str, str]]:
    """Return [(header, block_text)] for every [[providers]] / [[models]] block.

    A block ends at the next table header of any kind, so a table the fragment
    happens to carry after the last model (`[[mcp_servers]]`, say) can never
    ride along inside that model block and land in config.toml.
    """
    lines = text.split("\n")
    starts = [i for i, line in enumerate(lines) if HEADER_RE.match(line.strip())]
    blocks = []
    for index, start in enumerate(starts):
        header = lines[start].strip()
        if header not in BLOCK_HEADERS:
            continue
        end = starts[index + 1] if index + 1 < len(starts) else len(lines)
        chunk = "\n".join(lines[start:end]).strip("\n")
        if chunk.strip():
            blocks.append((header, chunk))
    return blocks


def block_identity(header: str, chunk: str) -> tuple:
    data = tomllib.loads(chunk)
    if header == "[[providers]]":
        return ("provider", data["providers"][0]["name"])
    item = data["models"][0]
    return ("model", item["name"], item.get("provider", "mistral"), item.get("alias"))


def block_label(header: str, chunk: str) -> str:
    data = tomllib.loads(chunk)
    if header == "[[providers]]":
        return data["providers"][0]["name"]
    model = data["models"][0]
    return f"{model.get('alias') or model['name']}@{model.get('provider', 'mistral')}"


def existing_identities(config_path: Path) -> set[tuple]:
    if not config_path.exists():
        return set()
    with config_path.open("rb") as handle:
        data = tomllib.load(handle)
    found: set[tuple] = set()
    for provider in data.get("providers") or []:
        found.add(("provider", provider["name"]))
    for model in data.get("models") or []:
        found.add(("model", model["name"], model.get("provider", "mistral"), model.get("alias")))
    return found


def merge_config(config_path: Path, dry_run: bool) -> list[str]:
    fragment = FRAGMENT.read_text(encoding="utf-8")
    present = existing_identities(config_path)
    missing = [
        (header, chunk)
        for header, chunk in split_blocks(fragment)
        if block_identity(header, chunk) not in present
    ]
    if not missing:
        return []
    added = [block_label(header, chunk) for header, chunk in missing]
    if dry_run:
        return added

    config_path.parent.mkdir(parents=True, exist_ok=True)
    if config_path.exists():
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(config_path, config_path.with_name(f"{config_path.name}.bak-kit-{stamp}"))
        text = config_path.read_text(encoding="utf-8")
        if text and not text.endswith("\n"):
            text += "\n"
    else:
        text = ""
    text += "\n# --- vibe-custom-setup: providers and models ---\n\n"
    text += "\n\n".join(chunk for _, chunk in missing) + "\n"
    config_path.write_text(text, encoding="utf-8")
    return added


def copy_tree_or_file(source: Path, target: Path, force: bool, dry_run: bool) -> str:
    if target.exists() and not force:
        return f"kept existing {target}"
    if dry_run:
        return f"would copy {source.name} -> {target}"
    if target.exists():
        backup = target.with_name(f"{target.name}.bak-{dt.datetime.now():%Y%m%d-%H%M%S}")
        shutil.move(str(target), str(backup))
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target)
    else:
        shutil.copy2(source, target)
    return f"copied {source.name} -> {target}"


def append_agents_pointer(home: Path, dry_run: bool) -> str:
    agents_md = home / "AGENTS.md"
    text = agents_md.read_text(encoding="utf-8") if agents_md.exists() else ""
    if AGENTS_MARKER in text:
        return "AGENTS.md already points at the skill"
    addition = (
        "\n\nSubagents can run on a different model and thinking level than the session: the\n"
        "`subagent-models` plugin generates one agent file per combination, spawned by\n"
        "`config_name`. Default is the session's own model and effort — a plain\n"
        "`agents.spawn` with `instructions`, no `config_name`. Use a `config_name` only\n"
        "when the session is told a specific model or effort, or told to choose for\n"
        "itself. Load the `subagent-models:subagent-models` skill for the mechanics and\n"
        "for the AA index, price and value tables it routes on.\n"
    )
    if dry_run:
        return f"would append the skill pointer to {agents_md}"
    agents_md.parent.mkdir(parents=True, exist_ok=True)
    agents_md.write_text(text.rstrip("\n") + addition, encoding="utf-8")
    return f"appended the skill pointer to {agents_md}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vibe-home", default=None)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-agents", action="store_true", help="do not regenerate subagent files")
    args = parser.parse_args(argv)

    home = Path(args.vibe_home).expanduser() if args.vibe_home else vibe_home()
    config_path = home / "config.toml"
    if not home.exists():
        raise SystemExit(f"{home} does not exist: install and sign in to Vibe first")

    print(f"Vibe home: {home}")
    steps = []

    added = merge_config(config_path, args.dry_run)
    steps.append(
        f"config.toml: {len(added)} blocks added ({', '.join(added)})" if added
        else "config.toml: providers and models already present"
    )

    steps.append(copy_tree_or_file(PLUGIN, home / "plugins" / "subagent-models", args.force, args.dry_run))
    steps.append(copy_tree_or_file(MOD, home / "apikey-mitm", args.force, args.dry_run))

    certs = home / "apikey-mitm" / "certs"
    if certs.exists() and (certs / "chain.pem").exists() and not args.force:
        steps.append(f"certs: kept existing set in {certs}")
    elif args.dry_run:
        steps.append(f"certs: would mint a new CA and leaf in {certs}")
    else:
        result = subprocess.run(
            [sys.executable, str(home / "apikey-mitm" / "make_certs.py"), "--out", str(certs)]
            + (["--force"] if args.force else []),
            capture_output=True, text=True,
        )
        steps.append("certs: minted" if result.returncode == 0 else f"certs: FAILED\n{result.stderr.strip()}")

    if not args.skip_agents:
        generator = home / "plugins" / "subagent-models" / "scripts" / "gen_agents.py"
        matrix = home / "plugins" / "subagent-models" / "skills" / "subagent-models" / "MATRIX.md"
        if args.dry_run:
            steps.append(f"agents: would regenerate from {home / 'config.toml'}")
        else:
            result = subprocess.run(
                [sys.executable, str(generator), "--config", str(config_path),
                 "--out", str(home / "agents"), "--matrix", str(matrix)],
                capture_output=True, text=True,
            )
            steps.append(f"agents: {result.stdout.strip() or result.stderr.strip()}")

    steps.append(append_agents_pointer(home, args.dry_run))

    for step in steps:
        print(f"  - {step}")

    print()
    print("Manual, in this order:")
    print("  1. Add MISTRAL_API_KEY=... to", home / ".env", "yourself (never paste it into a chat)")
    print("  2. Elevated shell:", home / "apikey-mitm" / "apply.cmd")
    print("     installs certs/ca.crt into the machine root store and adds")
    print("     '127.0.0.1 api.mistral.ai' to the hosts file")
    print("  3. Any shell: python \"%USERPROFILE%\\.vibe\\apikey-mitm\\proxy.py\"")
    print("     leave it running for every api-* model")
    print("  4. Restart Vibe Desktop, then run: python tools/verify.py")
    print("Nothing reaches api.mistral.ai while the hosts entry exists and the proxy is stopped.")
    print("Recovery: elevated", home / "apikey-mitm" / "rollback.cmd")
    return 0


if __name__ == "__main__":
    sys.exit(main())
