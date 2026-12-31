# Switchyard: technical write-up

Written 2026-12-08 at closeout, from `main` at `e522097`. `main` has since moved to `d54ed2d` (PR #9, admin page
styling only); the test and type-check counts below were re-run on the closure branch after that merge and did not
change. **Fake providers, illustrative prices. Not deployed.**
Every count below comes from a command run on that commit (named), the PRD, or `DECISIONS.md`. For the
step-by-step demo, see [`DEMO.md`](DEMO.md); for the plain-language summary, see [`EXEC_BRIEF.md`](EXEC_BRIEF.md).

## 1. The problem and the promise

Teams call model providers straight from their apps, so nobody can cap spend, an outage turns into every app
retrying at once, and the invoice cannot say who spent what or why (PRD section 1). Switchyard is a gateway that
chooses a model by policy, falls back when a provider is unhealthy, holds each team to a budget, serves exact
repeats from a cache, and writes a trace per request that adds up exactly to a ledger.

The promise it shares with its siblings: **every number can be traced to where it came from.** It governs spend
and reliability only. It never says an answer is good; that is Yardstick's job (PRD section 9). The Yardstick run in
`examples/yardstick/` is done by hand on fakes, not in CI; it measures wiring and latency numbers, not quality.

## 2. Shape of the code

Python 3.12, `src/` layout, pydantic v2, typer, pytest with Hypothesis, ruff, `mypy --strict`. `uv run mypy` checks
101 files with no issues.

| Layer | Modules (`src/switchyard/`) | What it does |
|---|---|---|
| Conventions | `money.py`, `clock.py`, `canonical.py` | Integer micro-dollars; an injected millisecond clock; canonical JSON so outputs are byte-stable |
| Data | `models.py`, `config_io.py`, `cases.py` | Catalog, policy, team config and golden-case files, validated at load |
| Decisions | `routing.py`, `breaker.py`, `budget.py`, `cache.py` | Which model, whether a provider may be called, whether a team may spend, whether a repeat is served |
| Execution | `engine.py`, `providers/fake.py` | Runs one request: route, cache, then per attempt breaker check, reserve, fake call, settle; retry, fall back or stop |
| Records | `ledger.py`, `trace.py`, `exceptions.py` | Append-only ledger; one trace per request; reconcile traces against the ledger; list unsettled holds |
| Outputs | `report.py`, `views/`, `policy_diff.py`, `sweep.py`, `demo.py`, `cli.py` | Daily report, static HTML views, route-change preview, stale-hold cleanup, the four-beat demo |
| HTTP (Phase 2) | `server/` | `POST /v1/chat/completions` on `127.0.0.1` only, a labelled fake tokenizer, JSON Lines sinks |

## 3. Decisions that carry the design

- **Money is an integer, rounded once, upward** (D-003, PRD 3.1). Prices are µUSD per million tokens; the cost of
  an attempt is one ceiling over input plus output. The ledger never records less than the exact cost, and no
  float touches a money path (invariant SW-07).
- **Reserve the worst case per attempt, settle after** (D-012, confirmed by Shane in D-121). An attempt reserves
  its model's cost at `max_output_tokens` before the call and settles the real cost after. Holds are tight and
  short; a request can be refused part-way through a fallback chain, and earlier charges stand. This is what lets
  SW-02 ("no overspend") hold even under Phase 2's concurrent requests.
- **One breaker per provider, plus a retry budget** (D-009, D-010). The breaker opens on a failure rate over a
  window with a minimum call count and allows one half-open probe. The retry budget allows retries only as a share
  of first attempts in a window. Together they bound calls to a failing provider (SW-06). In the demo's outage,
  five requests during the outage make 5 calls to the failing provider; retrying each once would make 10.
- **First matching rule wins, with a required catch-all** (D-005), so a reader finds the route by reading down
  the file. Every routing decision carries reasons complete enough to rebuild its chain (SW-08).
- **Exact cache only** (D-016, confirmed in D-124): per team, `temperature "0"` only, the key includes a hash of
  policy and catalog so a route change invalidates it, and a downgraded answer is never stored.
- **Every number on a view cites its source** (D-081). One helper writes every digit into an element whose
  `data-src` names ledger or trace lines and whose `data-rule` names the computation. A test recomputes every
  value independently and fails on a digit with no source. Pages are built with the standard library only (D-079):
  no JavaScript, no CDN, no template engine.
- **Show a broken run, don't hide it** (D-085). If traces and ledger disagree, the report refuses, but every view
  page renders with a banner naming the differences.

## 4. How it is tested

`uv run pytest` on `main`, 2026-12-08: **737 passed**.

- **Worked examples as a contract.** PRD section 11 lists 30 worked examples, each derived by hand. They are
  encoded in 15 golden case files (`fixtures/cases/`) and asserted by `tests/golden/`. CLAUDE.md forbids editing
  an expected value to make a test pass.
- **Invariants.** SW-01 to SW-09 (PRD section 10) live in `tests/invariants/`: six as Hypothesis property tests,
  three as source or golden scans (README, Design row). SW-09 scans `src/` for network and environment access.
- **Byte-for-byte checks.** CI regenerates the example report and the committed c02 views and fails on any diff
  (D-089). `tests/test_demo.py` regenerates the demo transcript and compares it byte for byte.
- **Offline proof.** On 2026-12-08 a fresh clone of `main` ran `switchyard demo` inside a network namespace with no
  route out (`unshare -n`), exited 0, and its output matched `examples/demo-transcript.txt` (`cmp` exit 0).
- **Independent review.** Pull requests were reviewed by a separate agent that had not seen the build, and the
  must-fix findings were fixed and recorded as decision rows (for example D-044 in Phase 1, D-117 in Phase 4,
  D-130 on PR #9).

## 5. What it does not do

From PRD section 12 and the README's Limits: real providers or keys, deployment, authentication beyond a team
header, a database or multi-process ledger (PRD Q13), semantic caching, streaming, tool calls, measuring answer
quality, and any load, latency or savings figure. Phase 2's exit criteria X20 and X21 (a Yardstick `http` target
run against the local server) are met by pull request #11, branch `phase-2-yardstick` (D-141): Yardstick gates a
route change by hand, on fakes, and reads latency but not cost (D-136). No Yardstick step runs in CI. The views have seven automated accessibility checks and an independent contrast review; no screen
reader or WCAG conformance audit was run (D-090).

## 6. What I would point a reviewer at

1. `examples/demo-transcript.txt`: the whole story in one file.
2. `examples/views/c02-provider-outage/index.html`: open it in a browser and pick any number's `data-src`.
3. `docs/switchyard/DECISIONS.md`: every judgment call, with options and how to change it.
4. `tests/invariants/`: the properties the engines must keep under random inputs.
