# api-badday

A small, open-source Python 3.11+ proxy that sits between your app and an API and deliberately injects failures so you can see how your app reacts.

> **Development only.** Do not run `api-badday` in production. It listens on `localhost` only and refuses non-localhost bind addresses.

## Current status — Step 1

Built in small steps. Step 1 includes:

- **`none`** — pass-through mode (forwards requests unchanged).
- **`rate-limit`** — returns HTTP `429 Too Many Requests` with a `Retry-After` header.
- Controls: `--rate` (decimal like `0.3` or percentage like `30%`), `--seed`, `--retry-after`, `--port`.
- Secret-safe reporting with retry observations and plain-language tips.
- Zero third-party runtime dependencies (Python 3.11 standard library only).
- Offline fake API, sample client app, and unit tests.

Planned for Step 2 (once Step 1 is reviewed):

- `slow`, `server-error`, `cut-off`, `bad-json`, `missing-field`, `stream-stop`.

## Quick start (offline demo)

No `pip install` required with Python 3.11+:

```bash
cd api-badday
python3 demo/run_step1_demo.py
```

Or run the three pieces in separate terminals:

```bash
# Terminal 1: start the fake API on http://127.0.0.1:9000
python3 demo/fake_api.py

# Terminal 2: start api-badday on http://127.0.0.1:8000
python3 -m api_badday --target http://127.0.0.1:9000 --scenario rate-limit --rate 50% --seed 42 --retry-after 1

# Terminal 3: point the sample app at localhost:8000
python3 demo/sample_app.py --base-url http://127.0.0.1:8000 --retries 2
```

Press `Ctrl+C` in Terminal 2 to print the summary report.

## Run unit tests

```bash
python3 -m unittest discover -s tests -v
```

## Safety

- Binds strictly to localhost (`127.0.0.1`, `localhost`, or `::1`).
- Never logs or saves `Authorization` headers, API keys, cookies, query parameter values, or request/response bodies.
- Overrides the default HTTP server log so raw query strings are never printed.
- Reports only what the proxy can actually observe (for example, whether a retry arrived and how long the client waited).

## License

MIT — see [LICENSE](LICENSE).
