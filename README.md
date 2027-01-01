# switchyard

An LLM gateway, built as engines you can read and test: routing by policy, fallback with circuit breakers,
per-team budgets, an exact-match cache, and a trace for every request that adds up exactly to a ledger.

**Every provider is a fake with scripted behaviour. No API key, no network call, no live model call. Every
price, budget, latency and token count is illustrative. Switchyard is not deployed and nobody uses it.** It is a
Lab Intelligence build-log project by Shane LaBounty, written as a portfolio piece. Its sibling,
[Yardstick](https://github.com/shanelabountyai/yardstick), measures answer quality; Switchyard governs spend and
reliability and never claims an answer is good.

## At a glance

| | |
|---|---|
| **Who it is for** | The four people in PRD section 2: a platform owner (one routing and fallback policy, proof an outage did not become a retry storm), a team lead with a budget (soft and hard limits and a choice of what happens at the limit), an app developer (one request shape, a machine-readable reason for every route, downgrade or refusal), a finance reviewer (an append-only ledger in whole micro-dollars that every trace and report ties back to) |
| **What was decided** | Money is integer micro-dollars with one ceiling per attempt (D-003). Each attempt reserves its worst case before the call and settles after (D-012). One breaker per provider plus a per-provider retry budget (D-009, D-010). First matching rule wins, with a required catch-all (D-005). Exact cache only, per team, `temperature "0"` only (D-016). Every number on a view cites its ledger or trace line (D-081). D-012 and D-016 were confirmed by Shane on 2026-12-07 (D-121, D-124). Every judgment call is a row in [`docs/switchyard/DECISIONS.md`](docs/switchyard/DECISIONS.md) |
| **What was left out** | Real providers and keys, deployment, authentication beyond a team header, a database, multi-process correctness, semantic caching, streaming, tool calls, measuring answer quality, and any measured load or latency figure (PRD section 12). The Yardstick gate on a route change runs by hand on fakes (below); wiring it into CI and `eval` blocks on rules are a design (PRD section 9) |
| **The complete journey** | A request arrives; a rule matches and the chain is built with a reason per model; the cache is checked; each attempt checks the breaker, reserves its worst case, calls a fake, settles; failures retry, fall back or stop; one trace is written. The ledger and traces then feed the daily report, the static views, `policy diff` for a proposed route change, and `sweep` for holds a crash left behind. The demo walks all of it in four beats |
| **Why someone comes back in week three** | Design intent, not usage: by mid-month a team lead reopens the budgets page and daily report to see period-to-date spend against the soft and hard limits and which reserves crossed them, and a platform owner runs `policy diff` before a cheaper route ships |
| **Design** | Pure Python 3.12 engines with an injected clock, no randomness and canonical JSON, so the same inputs give byte-identical traces, ledger and pages. Thirty worked examples in the PRD are a contract, asserted by golden tests. Nine invariants (SW-01 to SW-09): six as Hypothesis property tests, three as source or golden scans. Static HTML views with no JavaScript, CDN or server state |

## Quickstart

You need [uv](https://docs.astral.sh/uv/). From a fresh clone:

```sh
git clone https://github.com/shanelabountyai/switchyard
cd switchyard
uv sync --locked
uv run switchyard demo --out demo-output
```

`uv sync --locked` installs the pinned packages from `uv.lock`; it needs the network once (and fetches Python
3.12 if uv does not find it). The demo step needs no network: it runs golden cases in process under a fake clock
and opens no socket. `uv run --offline switchyard demo --out demo-output` runs it with uv's own network use off
too. `--out` must name a folder that does not exist or is empty.

The demo exits 0 and prints `4 of 4 beats ok` when every beat matches its golden values. Its full output is
committed as [`examples/demo-transcript.txt`](examples/demo-transcript.txt), and a test regenerates and compares
it on every run of the suite. [`docs/DEMO.md`](docs/DEMO.md) walks through it stop by stop.

## The four beats

| Beat | Case | What you see |
|---|---|---|
| 1. A provider outage | `c02-provider-outage` | `alder` fails for 20 s. One retry, then the retry budget says no, then the breaker opens at t=2050, a skip, a failed probe that reopens it, a probe that closes it. `birch` serves r1 to r5; `alder` serves r6 after the probe closes the breaker: 6 ok, 11 attempts, 5 failed, 650 µUSD |
| 2. A budget limit | `c04`, `c05`, `c08`, `c09`, `c10` | A soft limit flags and never blocks; `deny` refuses; `downgrade` serves a cheaper tier, or refuses when nothing fits; `allow_with_flag` goes over the hard limit up to its cap and refuses above it |
| 3. An exact cache hit | `c13-cache-exact` | A copy with two trailing spaces hits; a hit 1 ms before the TTL; a miss at the TTL. Two hits, no ledger entry for either |
| 4. A route change | `fixtures/policy-diff/` | `policy diff` shows `support-reply` moving from `alder-medium` to `alder-small`: worst case of one attempt 18000 to 1800 µUSD |

All amounts are illustrative µUSD (1 USD = 1,000,000 µUSD).

## Yardstick gating a route change (by hand, on fakes)

[`examples/yardstick/`](examples/yardstick/) holds a Yardstick `http` target for the Phase 2 gateway, a six-item
synthetic suite, two gate files and a script. With a clone of
[Yardstick](https://github.com/shanelabountyai/yardstick) at commit `49756c3`:

```sh
bash examples/yardstick/run-demo.sh /path/to/yardstick
```

It shows `policy diff` for a route change (`support-reply` moves from `alder-small` to `alder-medium`), runs the
suite through the gateway on `127.0.0.1:8600` under the old policy, pins that run as the baseline, runs it again
under the new policy, then gates the new run twice: a wiring gate passes (exit 0) and a gate allowing p95 latency
to rise at most 100 ms fails (400 ms to 900 ms, illustrative; exit 1). The output is committed as
[`examples/yardstick/transcript.txt`](examples/yardstick/transcript.txt); two runs give byte-identical output.

**The providers are fakes returning canned text, so a Yardstick run over them measures the wiring, cost and
latency numbers, not answer quality** (PRD section 9). Yardstick reads the gateway's latency but not its cost:
`cost_usd` is a six-decimal string and Yardstick requires a number, so cost is recorded as an integer µUSD field
and cannot be gated yet (D-136). The four routing headers are passed to Yardstick as environment variables, the
only way its `http` target sends a header (D-135). Nothing runs in CI except a test that checks the target
against a real gateway response and the committed run files (X20).

## How to read the views

The demo writes static pages for each case under `demo-output/<case>/views/`; c02's are also committed in
[`examples/views/c02-provider-outage/`](examples/views/c02-provider-outage/). Open `index.html` in any browser;
nothing loads from the network.

- `budgets.html`: one row per team and month: spent, held, committed, the limits from the team config, and how
  many reserves landed above the soft or hard limit.
- `ledger.html`: every ledger entry, anchored `#L<seq>`. Reserves, settles, releases and adjustments.
- `breakers.html`: breaker state changes and skipped calls per provider, as recorded on traces.
- `traces/index.html` and `traces/T<n>.html`: one page per request: the route reasons, events, attempts and the
  ledger entries each attempt reserved and settled. `T<n>` is the request's line in `traces.jsonl`.
- `daily.html`: the daily per-team cost report.

Every number on a page sits in an element whose `data-src` names the lines it comes from (`L<seq>` for a ledger
entry, `T<n>` and `T<n>.a<k>` for a trace and its attempt, `K<t>` for the team config) and whose `data-rule`
says how it was computed (D-081). A test recomputes every one independently. If `reconcile` finds a difference,
every page carries a banner saying so (D-085).

## Other commands

```sh
uv run switchyard replay fixtures/cases/c02-provider-outage.yaml      # one line per request; exit 1 on mismatch
uv run switchyard explain fixtures/cases/c02-provider-outage.yaml r3  # one request's reasons and attempts
uv run switchyard report fixtures/cases/c02-provider-outage.yaml      # the daily cost report
uv run switchyard views --case fixtures/cases/c13-cache-exact.yaml --out demo-output/views-c13
uv run switchyard policy diff fixtures/policy/illustrative-policy.yaml \
  fixtures/policy-diff/illustrative-policy-cheaper.yaml \
  --catalog fixtures/catalog/illustrative-catalog.yaml \
  --requests fixtures/policy-diff/illustrative-requests.yaml
uv run switchyard serve --help   # Phase 2: HTTP on 127.0.0.1 only, in front of the fakes
```

Checks, as CI runs them: `uv sync --locked`, `uv run ruff check . && uv run ruff format --check .`,
`uv run mypy`, `uv run pytest`, then the example report and example views drift steps in
[`.github/workflows/ci.yml`](.github/workflows/ci.yml).

## Limits

- **Fakes only.** Providers `alder`, `birch` and `cedar` are fictional, with scripted latency, errors and token
  counts. No real vendor's price, latency or quality is shown or implied.
- **Illustrative prices.** They live in [`fixtures/catalog/illustrative-catalog.yaml`](fixtures/catalog/illustrative-catalog.yaml) and are made up.
- **Not deployed.** The Phase 2 server binds to `127.0.0.1` only and has no authentication. Nothing is hosted.
- **Not measured.** No measured load, throughput, latency or cost-saving figure is claimed anywhere; latencies shown
  are the illustrative catalog's declared values.
- **Phase 2's Yardstick criteria are met by pull request #11 (branch `phase-2-yardstick`).** X20 is a CI test;
  X21 is a by-hand run against `switchyard serve`, output in `NEXT.md` (D-141). The Yardstick gate does not run in CI.
  See [`docs/RELEASE_NOTES.md`](docs/RELEASE_NOTES.md).
- **Single process.** The ledger lock is in one process; PRD question Q13 says what a shared store would need.
- License: MIT, copyright Lab Intelligence, LLC ([`LICENSE`](LICENSE), D-125).

## Where things are

- Spec: [`docs/switchyard/PRD.md`](docs/switchyard/PRD.md) (the 30 worked examples are section 11)
- Decisions: [`docs/switchyard/DECISIONS.md`](docs/switchyard/DECISIONS.md)
- Plans: [`docs/switchyard/IMPLEMENTATION_PLAN.md`](docs/switchyard/IMPLEMENTATION_PLAN.md) and `PHASE-1-PLAN.md` to `PHASE-4-PLAN.md`
- Golden cases: [`fixtures/cases/`](fixtures/cases/), described in [`fixtures/README.md`](fixtures/README.md)
- Demo walk-through: [`docs/DEMO.md`](docs/DEMO.md); release notes: [`docs/RELEASE_NOTES.md`](docs/RELEASE_NOTES.md)
- Session state: [`NEXT.md`](NEXT.md)
- Closeout: [`docs/EXEC_BRIEF.md`](docs/EXEC_BRIEF.md), [`docs/WRITEUP.md`](docs/WRITEUP.md), [`docs/COST_REVIEW.md`](docs/COST_REVIEW.md)
