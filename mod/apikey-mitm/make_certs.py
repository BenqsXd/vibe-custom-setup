#!/usr/bin/env python
"""Mint the interception CA and the api.mistral.ai leaf certificate.

Run once per machine. Never copy these files between machines: a CA key that
existed on another box, or in a chat log, is no longer a secret.

    python make_certs.py                 # writes ./certs
    python make_certs.py --out C:/Users/me/.vibe/apikey-mitm/certs
    python make_certs.py --force         # overwrite an existing set

Files produced, which is exactly what proxy.py and apply.cmd expect:

    ca.crt      CA certificate, installed into the machine root store
    ca.key      CA private key  -- sensitive, never leaves the machine
    leaf.key    api.mistral.ai private key, served by proxy.py
    leaf.crt    api.mistral.ai certificate
    chain.pem   leaf.crt + ca.crt, what proxy.py serves

Needs an openssl binary: on Windows, the one shipped with Git for Windows
("C:/Program Files/Git/usr/bin/openssl.exe") is enough.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HOST = "api.mistral.ai"
CA_SUBJ = "/CN=Vibe API-key interceptor CA"
LEAF_SUBJ = f"/CN={HOST}"

LEAF_EXT = f"""\
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:{HOST}
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid,issuer
"""

OPENSSL_CANDIDATES = (
    "openssl",
    r"C:/Program Files/Git/usr/bin/openssl.exe",
    r"C:/Program Files (x86)/Git/usr/bin/openssl.exe",
)


def find_openssl() -> str:
    for candidate in OPENSSL_CANDIDATES:
        found = shutil.which(candidate) or (candidate if Path(candidate).is_file() else None)
        if found:
            return found
    raise SystemExit("openssl not found; install Git for Windows or put openssl on PATH")


def run(openssl: str, *args: str) -> None:
    result = subprocess.run([openssl, *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"openssl {' '.join(args)} failed:\n{result.stderr.strip()}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent / "certs"))
    parser.add_argument("--days-ca", type=int, default=3650)
    parser.add_argument("--days-leaf", type=int, default=397)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    out = Path(args.out).expanduser().resolve()
    existing = [out / name for name in ("ca.crt", "ca.key", "leaf.key", "chain.pem")]
    if any(path.exists() for path in existing) and not args.force:
        print(f"{out} already holds a certificate set; pass --force to replace it")
        return 1

    openssl = find_openssl()
    out.mkdir(parents=True, exist_ok=True)
    for name in ("ca.crt", "ca.key", "leaf.key", "leaf.crt", "chain.pem", "leaf.csr", "leaf.ext"):
        (out / name).unlink(missing_ok=True)

    ca_key, ca_crt = out / "ca.key", out / "ca.crt"
    leaf_key, leaf_csr, leaf_crt = out / "leaf.key", out / "leaf.csr", out / "leaf.crt"
    ext = out / "leaf.ext"
    chain = out / "chain.pem"

    run(openssl, "req", "-x509", "-newkey", "rsa:2048", "-sha256", "-nodes",
        "-keyout", str(ca_key), "-out", str(ca_crt), "-days", str(args.days_ca),
        "-subj", CA_SUBJ,
        "-addext", "basicConstraints=critical,CA:TRUE",
        "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    run(openssl, "req", "-newkey", "rsa:2048", "-sha256", "-nodes",
        "-keyout", str(leaf_key), "-out", str(leaf_csr), "-subj", LEAF_SUBJ)
    ext.write_text(LEAF_EXT, encoding="utf-8")
    run(openssl, "x509", "-req", "-in", str(leaf_csr), "-CA", str(ca_crt),
        "-CAkey", str(ca_key), "-CAcreateserial", "-out", str(leaf_crt),
        "-days", str(args.days_leaf), "-sha256", "-extfile", str(ext))
    chain.write_text(leaf_crt.read_text() + ca_crt.read_text(), encoding="ascii")
    leaf_csr.unlink(missing_ok=True)
    ext.unlink(missing_ok=True)
    (out / "ca.srl").unlink(missing_ok=True)

    if os.name != "nt":
        for path in (ca_key, leaf_key):
            path.chmod(0o600)

    fingerprint = subprocess.run(
        [openssl, "x509", "-in", str(ca_crt), "-noout", "-fingerprint", "-sha256"],
        capture_output=True, text=True,
    ).stdout.strip().replace("sha256 Fingerprint=", "")

    print(f"wrote {out}")
    print(f"CA sha256: {fingerprint}")
    print("ca.key and leaf.key are secrets: keep this folder private, never commit it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
