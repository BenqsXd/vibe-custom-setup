# Mistral API-key relay (reference)

Older variant of the same idea, kept for reference. A loopback HTTP relay swaps
Vibe's sign-in token for a Mistral API key, so models whose provider points at
`http://127.0.0.1:8788/v1` bill the API key's plan.

Vibe treats a loopback base URL as a self-hosted deployment, which suppresses the
model catalogue, connectors and the platform credential. That is why the shipped
setup uses `apikey-mitm` instead: it keeps the real origin. Use this only if the
interception route cannot work on a machine.

## Use

```bash
python relay.py                 # 127.0.0.1:8788 -> https://api.mistral.ai
python relay.py --port 9000
```

Key resolution, first that applies: `--api-key`, the `MISTRAL_API_KEY` line of
`~/.vibe/.env`, then the environment variable. It never prints the key.

Point a provider at it:

```toml
[[providers]]
name = "mistral-apikey-relay"
api_base = "http://127.0.0.1:8788/v1"
api_key_env_var = "MISTRAL_API_KEY"
backend = "mistral"
```

Files whose provider names `mistral-apikey-relay` bill the key; everything else
keeps included usage. Stop the relay and those models fail with
"connection refused" — pick another model to continue.

## Notes

- Listens on `127.0.0.1` only and forwards any path (`/v1/chat/completions`,
  `/v1/models`, ...) upstream, streaming responses through unchanged.
- Mistral-hosted third-party models (GLM, DeepSeek) are not on every API plan; test
  one before relying on it.
