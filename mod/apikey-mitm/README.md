# api.mistral.ai API-key interceptor

Goal: bill selected models to the Mistral API key while every other call keeps
using included Vibe usage, in Vibe Desktop — which refuses to lend its sign-in
token to any origin other than `api.mistral.ai`.

How: keep the origin real and intercept it.

- `127.0.0.1 api.mistral.ai` in the hosts file, plus this folder's CA in the
  machine root store, sends `api.mistral.ai` traffic to `proxy.py`.
- Requests carrying `x-vibe-billing: apikey` get their `Authorization` replaced
  with the key from `~/.vibe/.env` and are billed to the API key. The config
  sets that header on the whole `mistral-apikey` provider.
- Every other request, including Vibe sign-in, the model catalogue, connectors and
  included-usage calls, is forwarded untouched.
- A request whose body names a model in `DEFAULT_ROUTES` (`api-deepseek`,
  `api-large`, `api-medium`) is marked automatically and its model id rewritten,
  which is the older convention; the shipped config sends real model ids with the
  header instead, so the route table is optional.

## Files

| File | Role |
| --- | --- |
| `proxy.py` | TLS interceptor, `127.0.0.1:443`, upstream via public DNS over UDP |
| `proxy.log` | Abnormal events only: a client that never completes its TLS handshake (with its PID and image name), upstream and resolver errors; rotates at 1 MB |
| `make_certs.py` | mints `certs/` (CA + `api.mistral.ai` leaf) with Git's openssl |
| `certs/ca.crt`, `certs/ca.key` | interception CA — **the private key is the sensitive part** |
| `certs/leaf.key`, `certs/chain.pem` | leaf certificate served by the proxy |
| `apply.cmd` | elevated: installs the CA, adds the hosts entry |
| `rollback.cmd` | elevated: deletes both |

`certs/` is git-ignored and must never be copied between machines. Mint a fresh
set per machine: `python make_certs.py`.

## Run

1. Elevated: `apply.cmd`
2. Any shell: `python "%USERPROFILE%\.vibe\apikey-mitm\proxy.py"` — it must stay
   open for `api-*` models.
3. Restart Vibe Desktop.
4. Health: `https://api.mistral.ai/__proxy/health` answers `{"proxy":"ok"}` once
   the CA is trusted.

Keep the provider's base URL as the real one. A loopback base URL makes Vibe treat
the install as a self-hosted deployment, which kills the model catalogue,
connectors and the platform credential.

## Risks

- While the hosts entry exists and the proxy is not running, nothing on this
  machine can reach `api.mistral.ai`: Vibe sign-in, Le Chat, updates. Recovery is
  `rollback.cmd`, or start the proxy.
- A machine-trusted CA is a machine-wide capability. Anyone who reads
  `certs/ca.key` can impersonate any site this machine trusts. Keep the folder
  private and delete both keys if the route is abandoned.
- Unverified: whether Vibe's model-call HTTP client honours the OS root store. It
  does on the Windows build this kit was written against; a client with bundled
  roots would reject the leaf. If a turn fails with a certificate error, run
  `rollback.cmd` and use the CLI route instead.
