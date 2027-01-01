# Switchyard release notes

**Not deployed, in every entry.** Every provider is a fake; there is no API key, no network call and no live
model call; prices are illustrative. There is no tag and no GitHub release; the version in `pyproject.toml` is still
`0.1.0`; its only change since Phase 1 is the Werkzeug pin (D-048). "Merged" below means merged into `main` of this repository, nothing more.

Each pull request and merge commit was checked with `git log -1 <commit>` and the GitHub pulls API on
2026-12-05. Test counts are the `uv run pytest` totals recorded in `NEXT.md` by the run that built each phase.

## Phase 2 Yardstick criteria, X20 and X21 (not deployed)

- Pull request from branch `phase-2-yardstick`, draft, **not merged** when written (2026-12-24). Shane's go: chat
  2026-12-24, "Yardstick + Switchyard demo" (D-133).
- Added: `examples/yardstick/` (the Yardstick `http` target, a six-item synthetic suite, two gate files,
  `run-demo.sh`, `run-serve-cli.sh`, a fake-clock launcher, the committed transcript and run files);
  `tests/http/test_yardstick_target.py` (8 tests, X20 and the demo's drift check); D-133 to D-142.
- Run by hand against Yardstick at `49756c3`: a route change gated twice, one pass (exit 0) and one fail on a p95
  latency rise (exit 1). Fakes only: wiring, cost and latency numbers, not answer quality.
- Found: Yardstick cannot read the gateway's string `cost_usd` (D-136); it sends headers only from environment
  variables (D-135). PRD section 9 corrected and given a per-step status.
- Changed: one line of `switchyard demo` output (the section 9 wording) and its committed transcript.
- No engine, fixture, golden, dependency or workflow change. Tests: 745 passed (737 before).
- Pre-merge review, 2026-12-30 (D-143 to D-146): the two scripts now refuse a crashed gate, an empty run and a
  changed Yardstick clone, and always stop their gateway; 17 new tests. 762 passed.

## Closure (not deployed)

- Pull request "Closure: switchyard", branch `closure/2026-12-07`, draft, **not merged** when written (2026-12-08).
- Added: [`EXEC_BRIEF.md`](EXEC_BRIEF.md) (the exec brief, kept in the repository: this run calls no document
  connector, D-132), [`WRITEUP.md`](WRITEUP.md) (technical write-up), [`COST_REVIEW.md`](COST_REVIEW.md) (GitHub
  Actions billable time 0 ms over 38 runs, read 2026-12-08; Claude session cost not measured).
- LinkedIn drafts: [`LINKEDIN_DRAFTS.md`](LINKEDIN_DRAFTS.md), two drafts, **unposted**; unchanged by closure.
- Verified 2026-12-08: a fresh clone of `main` (`e522097`) ran the demo with no network, exit 0, output equal to
  `examples/demo-transcript.txt`; 737 tests passed.
- No code, test, fixture, dependency or workflow change.

## Views redesign (not deployed)

- PR #9, merged 2026-12-08 as `d54ed2d` on Shane's request: the design brief (`docs/switchyard/DESIGN-BRIEF.md`),
  restyled static views, regenerated c02 example pages, MIT `LICENSE`, D-118 to D-131. No test edited.

## Phase 4: demo and closeout (not deployed)

- PR #8, "switchyard: Phase 4 (demo and closeout)", merged 2026-12-07 as `e522097` (GitHub pulls API, read
  2026-12-08).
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
- Open when merged: X20 and X21, the Yardstick `http` target and a run against it (D-064). Met on branch
  `phase-2-yardstick` (see the first entry).
- Tests: 574 passed.

## Merge policy (not deployed)

- PR #4, merged 2026-12-04 as `e6f8356`: merge if green (D-076) and the CLAUDE.md wording.

## Phase 1: pure engines (not deployed)

- PR #2, merged 2026-11-27 as `ac9e3de`. PRD and kickoff kit: PR #1, merged 2026-11-27 as `68882a5`.
- Added: routing, breaker and retry budget, ledger and budgets, exact cache, fake providers, engine, trace and
  reconcile, daily report, CLI; 15 golden cases covering the 30 worked examples; invariants SW-01 to SW-09.
- Tests: 284 passed.

## Known gaps (all phases)

- Phase 2 exit criteria X20 and X21 are met by pull request #11, branch `phase-2-yardstick` (D-141). Yardstick cannot gate on
  cost for this target yet (D-136).
- The "Shane to confirm" rows were answered on 2026-12-07 (D-121 to D-127): every default kept, MIT license
  added, AC-C2's condition written into the PRD, port 8600 confirmed.
- No browser, screen-reader or WCAG audit of the views; seven automated accessibility checks only (D-090).
- No load, throughput, latency or cost-saving measurement, and none is claimed.
- Single-process ledger lock; no shared store (PRD Q13). Not built: semantic caching, streaming, real providers.
- A failed file write inside `reserve` or `settle` under `serve` is fail-stop and leaves that attempt's breaker
  permit and retry grant unreturned (Phase 2 notes in `NEXT.md`).
