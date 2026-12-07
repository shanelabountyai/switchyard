# Switchyard release notes

**Not deployed, in every entry.** Every provider is a fake; there is no API key, no network call and no live
model call; prices are illustrative. There is no tag and no GitHub release; the version in `pyproject.toml` is still
`0.1.0`; its only change since Phase 1 is the Werkzeug pin (D-048). "Merged" below means merged into `main` of this repository, nothing more.

Each pull request and merge commit was checked with `git log -1 <commit>` and the GitHub pulls API on
2026-12-05. Test counts are the `uv run pytest` totals recorded in `NEXT.md` by the run that built each phase.

## Phase 4: demo and closeout (not deployed)

- Pull request: "switchyard: Phase 4 (demo and closeout)", branch `phase-4`, draft, **not merged** when written.
- Added: `switchyard demo` (`src/switchyard/demo.py`): four beats from existing golden cases and fixtures, run
  offline under a fake clock; `tests/test_demo.py` (11 tests); `examples/demo-transcript.txt`; this file, the
  README rewrite, `docs/DEMO.md`, `docs/LINKEDIN_DRAFTS.md`; D-107 onward.
- No engine change, no fixture or golden value change, no dependency change.
- Tests: 737 passed (726 before).

## Phase 3: admin views and reports (not deployed)

- PR #7, merged 2026-12-05 as `51f371a`. Plan: PR #6, merged 2026-12-05 as `6284a18`.
- Added: static HTML views (`switchyard views`) where every number cites its ledger or trace line (D-081);
  `switchyard policy diff`; `switchyard sweep`; an unsettled-holds section in `report`; committed example pages
  for c02 and a CI drift step.
- Tests: 726 passed.

## Phase 2: HTTP front (not deployed; not closed)

- PR #5, merged 2026-12-05 as `b038134`. Plan: PR #3, merged 2026-12-01 as `3d122bd`.
- Added: `switchyard serve`, `POST /v1/chat/completions` on `127.0.0.1` only, in front of the fakes; JSON Lines
  ledger and traces; a fake tokenizer; concurrency changes to the engine. Werkzeug `3.1.9` pinned (D-048).
- Open: X20 and X21, the Yardstick `http` target and a run against it (D-064). The Yardstick repository was not
  readable from the build runs.
- Tests: 574 passed.

## Merge policy (not deployed)

- PR #4, merged 2026-12-04 as `e6f8356`: merge if green (D-076) and the CLAUDE.md wording.

## Phase 1: pure engines (not deployed)

- PR #2, merged 2026-11-27 as `ac9e3de`. PRD and kickoff kit: PR #1, merged 2026-11-27 as `68882a5`.
- Added: routing, breaker and retry budget, ledger and budgets, exact cache, fake providers, engine, trace and
  reconcile, daily report, CLI; 15 golden cases covering the 30 worked examples; invariants SW-01 to SW-09.
- Tests: 284 passed.

## Known gaps (all phases)

- Phase 2 exit criteria X20 and X21 are open (D-064).
- The "Shane to confirm" rows were answered on 2026-12-07 (D-121 to D-127): every default kept, MIT license
  added, AC-C2's condition written into the PRD, port 8600 confirmed.
- No browser, screen-reader or WCAG audit of the views; seven automated accessibility checks only (D-090).
- No load, throughput, latency or cost-saving measurement, and none is claimed.
- Single-process ledger lock; no shared store (PRD Q13). Not built: semantic caching, streaming, real providers.
- A failed file write inside `reserve` or `settle` under `serve` is fail-stop and leaves that attempt's breaker
  permit and retry grant unreturned (Phase 2 notes in `NEXT.md`).
