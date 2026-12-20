# Working on Tradex Agent

This fork extends Tauric Research’s TradingAgents with Indian market data and a local browser dashboard. Research results must retain their market, date, source and completion status. Read [the dashboard contracts](docs/web-research-contracts.md) before changing an API.

## Repository map

| Path                                            | Owns                                                                                                                 |
| ----------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| `src/cli`, `src/headless`                       | Terminal UI, entry point, command parsing and noninteractive execution                                               |
| `web`, `src/web`                                | React browser screens and CSS, loopback HTTP API, job queue, session browsing and report delivery                    |
| `src/contracts`, `src/config`, `src/store`      | Shared types and limits, setting precedence and credential handling, locks and persistence                           |
| `src/engine`, `src/agents`, `src/models`        | Session lifecycle, tool loop and budgets, provider adapters and stream normalization                                 |
| `src/data`, `src/tools`, `src/compute`          | Source routing and freshness checks, validated tool contracts, numerical calculations                                |
| `specs/agents`, `specs/skills`                  | Research roles and procedures consumed by the application. Keep embedded definitions consistent with source changes. |
| `tests`, `docs`, `scripts`, `.github/workflows` | Offline fixtures and scenarios, API contracts, build and packaging utilities, CI and releases                        |

## Development commands

Run from the repository root with Git, Node 22 LTS (latest patch) or newer and npm. The lockfile supplies TypeScript, esbuild, Biome and Bun.

```sh
npm run ci:install
npm test
npm run typecheck
npm run lint
npm run build
npm run web
```

`npm test` compiles TypeScript fixtures into `.test-build/` and runs Node’s test runner. To repeat one compiled suite use `node --test .test-build/tests/web-jobs.test.js`. Recompile after edits. For release-affecting changes run `npm run compile` and, on a supported Unix target, `sh scripts/smoke.sh dist-bin/tradingagents /tmp/tradingagents-smoke` with a fresh scratch path. The default dashboard address is [localhost](http://127.0.0.1:8000). Use `npm run web -- --port 8123` if occupied.

## Implementation and review

- Follow strict TypeScript, NodeNext ESM and explicit `.js` suffixes on relative runtime imports. Prefer existing domain types and Zod schemas at boundaries. Use kebab-case filenames, camelCase functions and PascalCase types/components. Biome uses two spaces, double quotes, semicolons and a 110-column target. Scope formatting to touched files.
- Route new market sources through capabilities and the shared router. Verify venue, instrument and exchange timestamp before accepting fallback data. Preserve zero, missing, stale and unavailable as distinct states. Make historical queries exclude future observations.
- Keep local Host/Origin enforcement, request limits and cancellation intact. Redact keys and endpoint query strings before returning errors or persisting visible transcripts. Keep credentials, environment files, real session logs and machine-specific paths out of commits. Escape report content and validate link schemes.
- Preserve serialized dispatch, idempotency conflict detection and interrupted-job recovery. Bind configuration when a queued job starts. Exercise provider failures, cancellation and concurrent writes with isolated stores and deterministic fixtures.
- Use imperative commit subjects. Describe the observed problem, changed contract and verification in each PR. Separate upstream backports from fork features and preserve attribution. Follow [CONTRIBUTING.md](CONTRIBUTING.md) for new dependencies and [SECURITY.md](SECURITY.md) for private reports. Open a PR only when the maintainer asks.

## Reasoning budget

| Effort | Choose it when                                                                                                                              | Exit check                                                                      |
| ------ | ------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| Low    | A fact can be looked up directly, such as a release tag, command, label or single-file documentation edit                                   | Verify against the source or execute the command                                |
| Medium | One bounded feature crosses known interfaces, such as parsing a provider table or adding an HTTP response field                             | Run targeted fixtures, full tests, typecheck and lint                           |
| High   | Competing explanations involve multiple layers, such as queue recovery plus persistence, credential exposure or Python-to-TypeScript parity | Trace callers and failure paths, record assumptions and run an end-to-end check |

Record the actual model identifier, effort, decision and result with UTC time when collecting competition evidence. Increase effort when a targeted check fails to explain the behavior. Return to low effort for routine verification. Use sanitized excerpts for publication.
