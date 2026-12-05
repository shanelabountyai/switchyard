# Switchyard: Phase 4 plan (demo and closeout)

Scope (PRD section 14): a scripted demo with four beats (a provider outage, a budget limit, a cache hit, a route
change), the README, release notes and a review. Exit gate: **a clean clone runs the demo offline from the
README.** No real provider, no API key, no network call, no live model call, nothing deployed. Prices stay
illustrative. No dependency is added: `pyproject.toml` and `uv.lock` do not change (D-079).

Written 2026-12-05 in an unattended run that also builds it. Judgment calls are D-107 onward in `DECISIONS.md`.
Where this plan and the PRD disagree, the PRD wins. Where the demo and a worked example disagree, the worked
example wins and the demo is what changes.

## 1. Exit criteria

| # | Criterion | Evidence |
|---:|---|---|
| Z1 | `uv run switchyard demo --out demo-output` runs all four beats and exits 0 | `tests/test_demo.py`; the clean-clone run (Z6) |
| Z2 | Each beat's key outcome equals the golden values already in `fixtures/cases/` and the Phase 3 policy-diff test (PD-01 18,000 to 1,800). No golden value, worked example or fixture changes | `tests/test_demo.py`; `git diff --exit-code origin/main -- fixtures/ tests/golden/` exits 0 |
| Z3 | Each beat prints what happened and names the ledger lines, trace lines and view pages that prove it, and every file it names exists | `tests/test_demo.py::test_every_named_file_exists` |
| Z4 | The demo makes no network call and imports no server code | `tests/test_demo.py::test_demo_is_offline`; Z6 run with networking removed |
| Z5 | The demo is deterministic: two runs give byte-identical output and files; the committed transcript matches | `tests/test_demo.py` |
| Z6 | A fresh clone of the pushed branch, following the README verbatim, runs the demo with networking disabled for the demo step | commands and output in the PR body and `NEXT.md` |
| Z7 | README (with an "At a glance" block), `docs/DEMO.md`, `docs/RELEASE_NOTES.md`, `docs/LINKEDIN_DRAFTS.md` exist and every claim in them checks against the repository | independent review |
| Z8 | Gates as `ci.yml` runs them, green locally and in CI | PR body |

## 2. Demo script beats

All five budget cases and the others are existing golden cases, run in process under the fake clock by the
existing `run_case`. The demo adds no engine behaviour.

| Beat | Source | What it shows | Key outcome (golden) |
|---|---|---|---|
| 1 Outage | `c02-provider-outage` | `alder` fails for 20 s; retry, retry budget, breaker opens, skip, failed probe, probe closes it; `birch` serves | 6 ok, 11 attempts, 5 failed, 650 µUSD, 22 ledger entries, `alder` closed at the end (WE-06 to WE-11, WE-30) |
| 2 Budget | `c04`, `c05`, `c08`, `c09`, `c10` | soft limit flags; `deny` refuses; `downgrade` serves a cheaper tier, then refuses when nothing fits; `allow_with_flag` lets a reserve over the hard limit and refuses above the cap | WE-14, WE-15, WE-18, WE-19, WE-20, WE-21 |
| 3 Cache | `c13-cache-exact` | an exact hit on a request with two trailing spaces, a hit one millisecond before the TTL, a miss at the TTL | 2 hits, `avoided_micro` 320 each, 640 µUSD spent, 4 ledger entries (WE-24 to WE-27) |
| 4 Route change | `fixtures/policy-diff/` | `switchyard policy diff` moves `support-reply` from `alder-medium` to `alder-small` | PD-01 worst case 18,000 to 1,800 (change -16,200); PD-02 unchanged |

Each beat prints the case's "all golden expectations matched" line from `run_case`, and points at
`<out>/<case>/ledger.jsonl` (line n is `seq` n), `<out>/<case>/traces.jsonl` (line n is trace `T<n>`) and the
pages under `<out>/<case>/views/` (`ledger.html#L<seq>`, `traces/T<n>.html`, `breakers.html`, `budgets.html`).

## 3. Files

| Path | What |
|---|---|
| `src/switchyard/demo.py` | Runs the beats, returns a result, renders the transcript, writes the files |
| `src/switchyard/cli.py` | One new command, `demo` |
| `tests/test_demo.py` | End to end, golden values, files named exist, offline, deterministic, transcript |
| `examples/demo-transcript.txt` | The demo's stdout for `--out demo-output`, compared byte for byte by a test |
| `.gitignore` | `demo-output/` |
| `README.md`, `docs/DEMO.md`, `docs/RELEASE_NOTES.md`, `docs/LINKEDIN_DRAFTS.md` | Closeout docs |
| `docs/switchyard/DECISIONS.md`, `NEXT.md` | D-107 onward; hand-off |

## 4. Offline guarantee

The demo reads only files under `fixtures/` and writes only under `--out`. It imports no server module and no
network library (SW-09 already scans `src/`). A test runs it in a subprocess with `socket.socket.connect` and
`socket.create_connection` replaced by functions that raise, and checks that no `switchyard.server` or
`werkzeug` module was loaded. The clean-clone proof runs `uv sync --locked` with network (to install pinned
packages), then the demo inside `unshare -n` (no network interface but loopback-down) with `uv run --offline`.

## 5. Not in Phase 4

Deployment of any kind; a release tag or GitHub release; Phase 2's open X20 and X21 (Yardstick target, D-064);
answering the "Shane to confirm" rows (D-012, D-014, D-015, D-016, D-022, D-038, D-058 keep their defaults);
any engine change.
