#!/usr/bin/env python
"""Check that an installed kit is actually in place.

Read-only. Prints one PASS/FAIL line per check and exits non-zero if any
required check fails. Needs no Vibe session, no API call, and never reads
~/.vibe/.env beyond checking that the file exists.

    python tools/verify.py
    python tools/verify.py --vibe-home D:/vibe-home
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tomllib
from pathlib import Path

MARKER = "subagent-models:subagent-models"
HOST = "api.mistral.ai"
EXPECTED_BLOCKS = 21


def expected_agent_count(config: dict) -> int:
    total = 0
    for model in config.get("models") or []:
        levels = model.get("thinking_levels") or ([model["thinking"]] if model.get("thinking") else [None])
        total += len(levels)
    return total


def expected_threshold(cap: int) -> int:
    """Vibe caps auto_compact_threshold at window - 24000, or 3/4 of tiny windows."""
    headroom = cap - 24000
    return headroom if headroom >= 50000 else int(cap * 0.75)


class Report:
    def __init__(self) -> None:
        self.failed = 0

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}{': ' + detail if detail else ''}")
        if not ok:
            self.failed += 1

    def skip(self, name: str, why: str) -> None:
        print(f"SKIP  {name}: {why}")


def check_config(home: Path, report: Report) -> dict:
    config_path = home / "config.toml"
    report.check("config.toml exists", config_path.exists(), str(config_path))
    if not config_path.exists():
        return {}
    try:
        with config_path.open("rb") as handle:
            config = tomllib.load(handle)
    except tomllib.TOMLDecodeError as error:
        report.check("config.toml parses", False, str(error))
        return {}
    report.check("config.toml parses", True)

    providers = {p["name"]: p for p in config.get("providers") or []}
    report.check("provider 'mistral' defined", "mistral" in providers)
    report.check("provider 'mistral-apikey' defined", "mistral-apikey" in providers)
    marker = (providers.get("mistral-apikey") or {}).get("extra_headers") or {}
    report.check(
        "mistral-apikey carries the x-vibe-billing marker",
        marker.get("x-vibe-billing") == "apikey",
        repr(marker) if marker else "missing, api-* calls would bill included usage",
    )

    models = config.get("models") or []
    report.check("model blocks present", len(models) >= EXPECTED_BLOCKS, f"{len(models)} blocks")

    bad_caps, bad_thresholds = [], []
    for model in models:
        cap = model.get("max_context_length")
        if cap is None:
            bad_caps.append(f"{model.get('alias') or model['name']} (no max_context_length)")
            continue
        threshold = model.get("auto_compact_threshold")
        if threshold != expected_threshold(cap):
            bad_thresholds.append(
                f"{model.get('alias') or model['name']}: {threshold} != {expected_threshold(cap)}"
            )
    report.check("every model pins max_context_length", not bad_caps, "; ".join(bad_caps[:4]))
    report.check("every auto_compact_threshold at the allowed maximum", not bad_thresholds,
                 "; ".join(bad_thresholds[:4]))

    deepseek = [m for m in models if m["name"] == "deepseek-v4-1-flash-1017"]
    report.check("deepseek-v4-1-flash-1017 at 1048576", any(m.get("max_context_length") == 1048576 for m in deepseek),
                 f"{len(deepseek)} entries")
    return config


def check_plugin(home: Path, config: dict, report: Report) -> None:
    plugin = home / "plugins" / "subagent-models"
    for rel in ("plugin.json", "skills/subagent-models/SKILL.md",
                "skills/subagent-models/ROUTING.md", "skills/subagent-models/MATRIX.md",
                "scripts/gen_agents.py"):
        report.check(f"plugin file {rel}", (plugin / rel).is_file())

    skill = plugin / "skills" / "subagent-models" / "SKILL.md"
    if skill.is_file():
        text = skill.read_text(encoding="utf-8")
        lowered = text.lower()
        report.check("skill states the inherit-by-default rule",
                     "default: inherit the session" in lowered and "no `config_name`" in lowered)
        report.check("skill keeps the routing data", "ROUTING.md" in text and "MATRIX.md" in text)

    agents_md = home / "AGENTS.md"
    report.check("AGENTS.md points at the skill",
                 agents_md.is_file() and MARKER in agents_md.read_text(encoding="utf-8"))

    aliases = {m.get("alias") for m in config.get("models") or [] if m.get("alias")}
    aliases |= {m["name"] for m in config.get("models") or [] if not m.get("alias")}
    files = sorted((home / "agents").glob("spawn-*.toml")) if (home / "agents").is_dir() else []
    want = expected_agent_count(config)
    report.check("generated subagent files match the model matrix", len(files) == want,
                 f"{len(files)} files, {want} expected")

    broken, unknown = [], []
    for path in files:
        try:
            with path.open("rb") as handle:
                data = tomllib.load(handle)
        except tomllib.TOMLDecodeError as error:
            broken.append(f"{path.name}: {error}")
            continue
        if "instructions" not in data:
            broken.append(f"{path.name}: instructions not at top level")
        if any("instructions" in entry for entry in data.get("models") or []):
            broken.append(f"{path.name}: instructions nested under [[models]]")
        if data.get("agent_type") != "subagent":
            broken.append(f"{path.name}: agent_type is {data.get('agent_type')!r}")
        if data.get("active_model") not in aliases:
            unknown.append(f"{path.name}: {data.get('active_model')}")
    report.check("every generated file is a valid subagent", not broken, "; ".join(broken[:3]))
    report.check("every generated file names a configured alias", not unknown, "; ".join(unknown[:3]))


def check_machine(home: Path, report: Report) -> None:
    hosts = Path(os.environ.get("SystemRoot", r"C:/Windows")) / "System32/drivers/etc/hosts"
    if hosts.exists():
        entry = f"127.0.0.1 {HOST}"
        present = entry in hosts.read_text(errors="replace")
        report.check("hosts redirects api.mistral.ai", present,
                     entry if present else "missing: the API-key route is OFF (elevated apply.cmd re-enables it)")
    else:
        report.skip("hosts redirect", f"{hosts} not found")

    ca = home / "apikey-mitm" / "certs" / "ca.crt"
    report.check("interception CA files exist", ca.is_file() and (ca.parent / "chain.pem").is_file())

    if os.name == "nt" and ca.is_file():
        thumbprint = ca_thumbprint(ca)
        if not thumbprint:
            report.skip("interception CA in the machine root store", "openssl not found")
        else:
            found = subprocess.run(["certutil", "-store", "Root", thumbprint],
                                   capture_output=True, text=True)
            report.check("interception CA in the machine root store", found.returncode == 0,
                         f"thumbprint {thumbprint[:16]}... run apply.cmd elevated if missing")

    report.check("~/.vibe/.env exists (key content never read)", (home / ".env").is_file())


def ca_thumbprint(ca: Path) -> str:
    for candidate in ("openssl", r"C:/Program Files/Git/usr/bin/openssl.exe"):
        binary = shutil.which(candidate) or (candidate if Path(candidate).is_file() else None)
        if not binary:
            continue
        result = subprocess.run([binary, "x509", "-in", str(ca), "-noout", "-fingerprint", "-sha1"],
                                capture_output=True, text=True)
        if result.returncode == 0:
            return result.stdout.strip().split("=", 1)[-1].replace(":", "").lower()
    return ""


def check_proxy(home: Path, report: Report) -> None:
    """Talk to the proxy on 127.0.0.1 directly.

    Not through DNS: with no hosts entry, api.mistral.ai resolves to the real
    origin, and a URL-based check would test Cloudflare instead of the proxy.
    """
    ca = home / "apikey-mitm" / "certs" / "ca.crt"
    context = ssl.create_default_context(cafile=str(ca)) if ca.is_file() else ssl.create_default_context()
    try:
        with socket.create_connection(("127.0.0.1", 443), timeout=3):
            pass
    except OSError:
        report.check("proxy listening on 127.0.0.1:443", False, "start proxy.py")
        return
    report.check("proxy listening on 127.0.0.1:443", True)
    crlf = bytes([13, 10])
    request = crlf.join([b"GET /__proxy/health HTTP/1.1", b"Host: " + HOST.encode(),
                         b"Connection: close", b"", b""])
    try:
        with socket.create_connection(("127.0.0.1", 443), timeout=5) as raw:
            with context.wrap_socket(raw, server_hostname=HOST) as tls:
                tls.sendall(request)
                body = b""
                while True:
                    chunk = tls.recv(4096)
                    if not chunk:
                        break
                    body += chunk
        payload = body.split(crlf + crlf)[-1]
        report.check("proxy answers /__proxy/health with the CA trusted", b'"proxy":"ok"' in payload,
                     payload[:120].decode("utf-8", "replace"))
    except Exception as error:  # noqa: BLE001 - report any failure verbatim
        report.check("proxy answers /__proxy/health with the CA trusted", False,
                     f"{type(error).__name__}: {error}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vibe-home", default=None)
    args = parser.parse_args(argv)
    home = Path(args.vibe_home).expanduser() if args.vibe_home else Path(
        os.environ.get("VIBE_HOME") or Path.home() / ".vibe"
    ).expanduser()

    print(f"Vibe home: {home}\n")
    report = Report()
    config = check_config(home, report)
    if config:
        check_plugin(home, config, report)
    check_machine(home, report)
    check_proxy(home, report)

    print()
    if report.failed:
        print(f"{report.failed} check(s) failed")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
