# Desktop launchers

Four double-clickable `.cmd` files for the API-key route, so the elevated and
window-keeping steps do not need a terminal. They are thin wrappers: each one
calls the real script in `%USERPROFILE%\.vibe\apikey-mitm\`, so run
`python tools/install.py` once before the first one.

| File | Needs admin | Calls | Effect |
| --- | --- | --- | --- |
| `1 - INSTALL once (admin).cmd` | yes | `apply.cmd` | installs `certs/ca.crt` into the machine root store, adds `127.0.0.1 api.mistral.ai` to the hosts file |
| `2 - START api billing.cmd` | no | `proxy.py` | starts the interceptor in the foreground; keep the window open for `api-*` models |
| `3 - STOP api billing.cmd` | no | PowerShell | kills the python process holding port 443, and only that process |
| `4 - REMOVE (admin).cmd` | yes | `rollback.cmd` | removes the CA and the hosts entry, then reminds about the keys and the config |

Launchers 1 and 4 re-launch themselves through `Start-Process -Verb RunAs` when
the window is not elevated, so the UAC prompt appears on their own. Both check
that `apply.cmd` or `rollback.cmd` exists before asking for elevation.

## Python lookup

`2 - START` does not assume a `python` on PATH. Order:

1. `%USERPROFILE%\.vibe\apikey-mitm\python\python.exe` — an explicit copy.
2. `%USERPROFILE%\scoop\apps\python\current\python.exe`
3. `%USERPROFILE%\scoop\shims\python.exe`
4. `%USERPROFILE%\.local\bin\python.exe`
5. any `%LOCALAPPDATA%\Programs\Python\Python3*\python.exe`
6. `where python`

A path containing `WindowsApps` is rejected: that is the Microsoft Store stub,
which opens the Store instead of running the script. On a machine with no usable
interpreter, drop one at `%USERPROFILE%\.vibe\apikey-mitm\python\python.exe`.

## Guards

- `2 - START` refuses to run when `proxy.py` or the hosts entry is missing: a
  proxy with no redirect receives no traffic.
- `2 - START` exits without starting a second copy when port 443 is already held
  by python, and refuses to run when another program holds it.
- `3 - STOP` refuses to kill a process on port 443 whose image name does not
  start with `python`, so an unrelated service that grabbed the port is never
  terminated.

Stopping the proxy cuts every request in flight through it, including a Vibe turn
that is mid-answer. Stop it when idle, not while something is running.

## Order

```text
python tools/install.py          (once, from the repo)
1 - INSTALL once (admin).cmd     (once, elevated)
2 - START api billing.cmd        (every session that uses api-* models)
3 - STOP api billing.cmd         (when done, or just close its window)
4 - REMOVE (admin).cmd           (only to abandon the route)
```

## Notes

- These are Windows-only. On macOS/Linux the same three steps are a shell
  command, an elevated trust-store install, and one hosts line; see `SETUP.md`.
- `4 - REMOVE` leaves the certificate files on disk. Delete `certs/ca.key` and
  `certs/leaf.key`, and remove the `mistral-apikey` provider and the `api-*`
  models from `~/.vibe/config.toml`, if the route is abandoned for good.
- While launcher 1 is applied and launcher 2 is closed, nothing on the machine
  reaches `api.mistral.ai`: sign-in, Le Chat and updates all fail. That is the
  intended failure mode: start the proxy, or run launcher 4.
