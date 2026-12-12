# Web interface

The web interface runs the same TradingAgents engine and stores the conversation in the usual local
session directory. It includes a research chat, model picker, live agent graph and timeline, cited sources,
specialist reports, and Markdown report export. The graph uses native SVG; there is no frontend build or
graph-library dependency.

## Requirements

- Node.js 22 or newer.
- A model configured as described in [Models](models.md). The web picker offers models for providers that
  are already configured; connect another provider with the existing CLI before selecting it.
- On Windows, use WSL2 with a supported Linux distribution. Native Windows execution is not supported.

## Development

From the repository root in WSL/Linux:

```bash
npm ci
npm run dev:web
```

Open <http://127.0.0.1:3000>. `bun --watch` runs the TypeScript entry point directly and restarts it when
source files change.

## Production

Build and start the compiled CLI:

```bash
npm ci
npm run build
npm run web
```

The installed executable can also start the interface with `tradingagents web`. Set `PORT` to choose a
different local port, for example `PORT=8080 npm run web`. Stop the server with Ctrl+C.

## WSL2 and browser access

Run the commands inside the WSL/Linux terminal, then open `http://127.0.0.1:3000` (or the configured
port) in a browser on Linux or Windows. WSL2 localhost forwarding normally makes the Windows browser reach
the Linux service through `localhost`. The app intentionally binds only to `127.0.0.1`; it does not expose
the interface to the LAN. If localhost forwarding is disabled in a custom WSL setup, enable WSL localhost
forwarding rather than binding the service to `0.0.0.0`.

## Credentials and local security

API keys, provider addresses, and ChatGPT sign-in data are read by the backend from TradingAgents'
existing environment variables and private configuration files. They are never returned by the web API
or embedded in browser assets. The server accepts loopback connections only, validates the host and
same-origin requests, limits JSON request size, and does not enable CORS. Keep the local machine and
browser profile trusted; the interface has no separate login because it is not intended for public or
multi-user hosting.

The web session is saved locally like a CLI session. Provider network requests still go to the provider
you have configured, as described in [Models](models.md).
