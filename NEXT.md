# NEXT: Switchyard

## 2026-12-08: PR #9 reviewed and fixed; closure built (scheduled run, branch `closure/2026-12-07`)

**Closure status: done in the repository, not merged.** The plan ends at Phase 4; no Phase 5 was started.
**Nothing is deployed. Every provider is a fake. No API key, no network call, no live model call. Prices are
illustrative.** Shane's go: chat 2026-12-07, "Review #9 + closeout". No connector was called; GitHub only through
`gh api`.

### PR #9 (`views-design`): review, fixes, CI

- An independent review agent that had not seen this run's reasoning gave **FAIL, one must-fix**: the keyboard
  focus outline `#a84f00` was 2.75:1 on the new navy header and 1.76:1 on the current tab, under 3:1. The
  existing test checks the page background only, so it stayed green.
- Fixed on `views-design` (`f52ae7b`, `2e8d5f8`, `c7165c7`; D-130, D-131): header links get a `#ffc46b` inset
  outline (9.72:1 on navy, 6.22:1 on the current tab); the config hash wraps (first request-page table 358px wide
  at 390px); print shows the header as ink on white; Traces is `aria-current="true"` from a request page; the
  brief matches the CSS. Example pages regenerated. **No test edited.**
- Checked in Chromium after the fixes: document scroll width equals the viewport at 390px and 1280px on the seven
  pages checked; focused nav link outline `rgb(255, 196, 107)`, offset -3px.
- Passed in review: the escaping test's closed tag list (unchanged; every emitted tag is in it), every text pair
  4.5:1 or more, provenance unchanged on all 12 pages, no change under `tests/`, `fixtures/`, `.github/`,
  `pyproject.toml`, `uv.lock`.
- Gate on `c7165c7`: `uv sync --locked` 0; ruff check "All checks passed!"; ruff format "117 files already
  formatted"; mypy "Success: no issues found in 101 source files"; pytest **737 passed**; report and views drift
  clean. CI `check`: **success**.
- Review summary comment posted on #9.

### Closure (this branch, from `main` `e522097`)

| Item | Status | Where |
|---|---|---|
| Verification | done 2026-12-08: fresh clone of `main`, `uv sync --locked` exit 0, `unshare -n uv run --offline switchyard demo` exit 0, "4 of 4 beats ok", `cmp` with `examples/demo-transcript.txt` exit 0; gate on the clone: ruff 0, format 116 files, mypy 101 files, **737 passed**, report and views drift clean | this section |
| Demo script | already existed, unchanged | `docs/DEMO.md` |
| Exec brief | new, repository file (no document connector, D-132) | `docs/EXEC_BRIEF.md` |
| LinkedIn drafts | already existed (Shane edited 2026-12-07, D-129), unchanged, unposted | `docs/LINKEDIN_DRAFTS.md` |
| Cost review | new: GitHub Actions billable 0 ms over 38 runs (API, 2026-12-08); Claude session cost **not measured** | `docs/COST_REVIEW.md` |
| Release notes | Phase 4 marked merged (#8, `e522097`); closure entry added | `docs/RELEASE_NOTES.md` |
| Technical write-up | new | `docs/WRITEUP.md` |
| Decision | D-132 (closeout scope) | `docs/switchyard/DECISIONS.md` |

### Not verified

- No screen reader or WCAG conformance audit of the views; no speed, load or savings figure (none claimed).
- Brief section 9 of PR #9 says before/after screenshots were sent to Shane; nothing in the repository records it.
- The cost of the Claude sessions; the account's GitHub billing page.
- A machine with only uv installed (this container already had Python 3.12).

### Open

- **Merge order conflict (one file):** #9 adds D-118 to D-131 and this PR adds D-132, both appended to
  `docs/switchyard/DECISIONS.md` after D-117. Whichever merges second needs `main` merged into its branch; keep
  every row, in number order. Every other file merges cleanly (checked by applying this branch's diff onto
  `views-design`).
- X20 and X21 (Phase 2, Yardstick) wait on D-128.

### You:

- You: merge #9 first (CI green, its must-fix is fixed). Merge-if-green (D-076) may do it for you.
- You: then merge `main` into `closure/2026-12-07` (no force-push), keep D-118 to D-132 in order, and merge the
  closure PR.
- You: read `docs/EXEC_BRIEF.md`; if you want it as a shared document, copy it there yourself.
- You: post or bin the two drafts in `docs/LINKEDIN_DRAFTS.md`.
- You: add `shanelabountyai/yardstick` to the scheduled task's repositories to close X20 and X21 (D-128).

## 2026-12-05: Phase 4 built (demo and closeout; unattended run, branch `phase-4`)

**Phase 4 is built: `uv run switchyard demo --out demo-output` runs 4 of 4 beats offline, and a fresh clone of
the pushed branch ran it with no network.** PR #7 had merged, so `phase-4` was cut from `main` `51f371a` and the
draft PR is based on `main` (D-107). **Nothing is deployed. Every provider is a fake. No API key, no network call,
no live model call. Prices are illustrative.** No dependency was added; `pyproject.toml`, `uv.lock`, `ci.yml`,
`fixtures/` and every existing test are unchanged.

### What was built

| Path | What it is |
|---|---|
| `docs/switchyard/PHASE-4-PLAN.md` | Exit criteria Z1 to Z8, the beats, files, offline guarantee |
| `src/switchyard/demo.py`, `cli.py` | `switchyard demo`: c02 (outage), c04/c05/c08/c09/c10 (budget), c13 (cache), the policy-diff fixtures (route change); writes ledger, traces and views per case |
| `tests/test_demo.py` (11 tests), `examples/demo-transcript.txt` | End to end, golden values read from the case files, files named exist, offline, deterministic, exit 1 and 2, transcript byte-compare |
| `README.md`, `docs/DEMO.md`, `docs/RELEASE_NOTES.md`, `docs/LINKEDIN_DRAFTS.md` | Closeout docs; drafts are "Drafted, unposted" |
| `docs/switchyard/DECISIONS.md` | D-107 to D-117 |

### Exit criteria

| # | Met? | Evidence |
|---:|---|---|
| Z1 | met | `test_demo_runs_every_beat`; clean-clone run below, exit 0, "4 of 4 beats ok" |
| Z2 | met | `test_every_case_matches_its_golden_file`, `test_key_outcomes_are_printed`; `git diff --exit-code origin/main -- fixtures/ tests/golden/ pyproject.toml uv.lock .github/`: exit 0 |
| Z3 | met | `test_every_named_file_exists` |
| Z4 | met | `test_demo_is_offline`; demo under `unshare -n` exit 0 |
| Z5 | met | `test_demo_is_deterministic`, `test_committed_transcript_matches`; clean-clone `cmp` exit 0 |
| Z6 | met, with one deviation | below: the clone used `--branch phase-4`, because the README's plain clone gives `main`, which has no demo until this PR merges |
| Z7 | met after review fixes | independent review: 4 must-fix, 8 should-fix, all fixed (D-117) |
| Z8 | local green; CI see the PR | gate below |

### Gate

Before (base `main` `51f371a`): `uv sync --locked` 0; ruff 0 ("All checks passed!", 110 files formatted); mypy 0
(99 files); pytest 0, **726 passed**; example report 0; example views 0.
After (`ff7995d`): `uv sync --locked` 0; ruff 0 (116 files formatted); mypy 0 (101 files); pytest 0, **737
passed**; example report 0; example views 0.

### Clean-clone proof (2026-12-05, in a fresh temp directory)

```text
$ git clone --branch phase-4 https://github.com/shanelabountyai/switchyard   # exit 0
$ cd switchyard; git rev-parse --short HEAD                                     # ff7995d
$ uv sync --locked                                                              # exit 0
$ unshare -n uv run --offline switchyard demo --out demo-output                 # exit 0
Fake providers, illustrative prices. Not deployed.
...
  4 of 4 beats ok; 74 files written under demo-output
$ cmp demo.out examples/demo-transcript.txt                                     # exit 0
$ unshare -n uv run switchyard demo --out demo-output-2                         # exit 0 (the README's exact demo command)
```

`unshare -n` runs the command in a network namespace with no route out (checked first: a socket connect from
inside it fails with "Network is unreachable").

### Not verified

- A machine with only uv installed: this container already had Python and uv. uv fetching Python 3.12 was not exercised.
- The README's plain `git clone` (default branch) runs the demo only after this PR merges.
- No browser look at the demo's pages; no WCAG audit (D-090).
- Yardstick's README, DEMO and RELEASE_NOTES were not readable (D-113); the docs use this repo's own format.
- The reviewer did not re-review its fixes.

### You:

- You: review the PR; merge-if-green (D-076) applies if CI is green and no must-fix is open.
- You: click through `docs/DEMO.md` after running the demo, opening `demo-output/c02-provider-outage/views/index.html`.
- You: edit `docs/LINKEDIN_DRAFTS.md`; draft 2's career sentence is yours to confirm or cut. Nothing is posted.
- You: the carried items stand: X20 and X21 (Yardstick, D-064), the "Shane to confirm" rows (D-012, D-014,
  D-015, D-016, D-022 license, D-038, D-058 port 8600).

## 2026-12-05: Phase 3 built (unattended run, branch `phase-3`)

**Phase 3 (admin views and reports) is built and tested offline: 19 of 19 exit criteria met, CI green on
`db452a2` (PR #7).** It holds until #5 (Phase 2) and #6 (the plan) merge: `phase-3` was cut from
the `phase-3-plan` head `42e4bf7` because neither had merged (D-098). **Nothing is deployed. Every provider is
a fake. No API key, no network call, no live model call. Prices are illustrative.** No dependency was added;
`pyproject.toml` and `uv.lock` are unchanged.

### What was built

| Path | What it is |
|---|---|
| `src/switchyard/exceptions.py` | Unsettled holds and adjustments (D-086). `unsettled_reserve_seqs`, `section` |
| `src/switchyard/trace.py`, `report.py` | Additive: `reconcile(..., explained_reserves=)`, `daily_rows(..., allow_unsettled=)`, `render_exceptions_markdown`, `render_markdown(..., source=, unsettled_listed=)` (D-096). Defaults give Phase 1's results |
| `src/switchyard/sweep.py`, `labels.py` | `switchyard sweep` writes a new file: the input's bytes plus `release` lines (D-087) |
| `src/switchyard/policy_diff.py`, `config_io.py`, `fixtures/policy-diff/` | `switchyard policy diff` and its illustrative fixtures (D-088) |
| `src/switchyard/views/` | `sources.py`, `model.py`, `html.py`, `render.py`: static HTML views with every number carrying `data-src` and `data-rule` (D-081) |
| `src/switchyard/cli.py` | `views`, `sweep`, `policy diff`; `report` gains `--ledger`, `--traces`, `--teams` and the exceptions section |
| `examples/views/c02-provider-outage/` and `.github/workflows/ci.yml` | Committed example pages and one CI drift step (D-089) |
| `tests/views/` (13 files), `tests/test_exceptions.py`, `test_sweep.py`, `test_policy_diff.py`, `test_cli_phase3.py` | New tests. **No existing test file changed** |
| `docs/switchyard/DECISIONS.md` | D-096 to D-106 |

### Exit criteria

| # | Met? | Evidence |
|---:|---|---|
| Y1 | met | gate below; CI `check` green on `db452a2` (push and pull_request runs, 726 passed); `test_generators_reach` passes unedited |
| Y2 | met against the base | the Y2 `git diff --exit-code` against `origin/phase-3-plan`: exit 0; `git diff --stat -- tests/`: 18 files added, 0 modified. Against `main` it lists Phase 2's own files until #5 merges (D-098) |
| Y3 | met | `tests/views/test_provenance.py::test_every_digit_has_a_source` (15 cases, a served c02 run, a stopped run, a swept run) |
| Y4 | met | `test_every_number_is_derived`; `test_the_derivation_catches_a_wrong_source_a_wrong_sum_and_a_wrong_text`; `test_every_expected_row_is_shown` |
| Y5 | met | `tests/views/test_worked_examples_views.py` (WE-17, WE-30, WE-08 to WE-11, WE-22, WE-23, WE-25, WE-04) |
| Y6 | met | `tests/views/test_offline.py`; SW-09 unedited |
| Y7 | met | `tests/views/test_determinism_views.py` |
| Y8 | met (basics only, no WCAG claim) | `tests/views/test_a11y.py` |
| Y9 | met | `tests/views/test_escaping.py` |
| Y10 | met | `tests/views/test_served_views.py`, 14 cases byte-identical (D-103) |
| Y11 | met | `tests/views/test_pages.py::test_unreconciled_run_shows_banner` |
| Y12 | met | `tests/test_policy_diff.py`, `tests/test_cli_phase3.py`: PD-01 18,000 to 1,800 (change -16,200), PD-02 unchanged, exit 1/0/2 |
| Y13 | met | `tests/test_sweep.py`, `tests/test_cli_phase3.py` |
| Y14 | met | `tests/test_exceptions.py`, `test_pages.py::test_swept_run_lists_the_hold_on_budgets_and_daily` |
| Y15 | met | `tests/test_cli_phase3.py` (c02 unchanged, c04 lists the opening adjustment, swept files) |
| Y16 | met | SW-07 unedited and covering the new modules; `test_every_usd_figure_is_format_usd_of_the_same_int` |
| Y17 | met | `test_pages.py::test_every_page_is_labelled`; label first line of `sweep` and `policy diff`; `"label"` in the JSON |
| Y18 | met | `test_cli_phase3.py::test_phase3_commands_do_not_import_the_server` |
| Y19 | met | README status line, `fixtures/README.md`, this section, D-096 to D-106 |

### Gate

Before (base `42e4bf7`): `uv sync --locked` 0; ruff 0 (83 files formatted); mypy 0 (72 files); pytest 0, **574
passed**; example report 0. After (`db452a2`): all 0; ruff 110 files; mypy 99 files; **726 passed**; example
report 0; example views 0.
D-065 stub measurement (build step 1): 574 passed with a stub of view-like literals loaded (D-098).

### Not verified

- No browser, screen-reader or WCAG audit; the accessibility checks are the seven automated ones in plan 5.5.
- No measurement of any kind: no load, size or speed figure is claimed.
- Y2 against `main` (needs #5 merged).

### You:

- You: merge #5, then #6; this PR then needs its base changed to `main` (GitHub does it when `phase-3-plan` is
  deleted). Re-run the Y2 commands against `main`.
- You: skim D-096 to D-106, especially D-097 (how the derivation finds a row's scope) and D-099 (which attempt a
  retry event belongs to). Change any default with a new row.
- You: open `examples/views/c02-provider-outage/index.html` in a browser for a look; no browser check was run.
- You: the carried Phase 2 items stand: X20 and X21 (Yardstick, D-064), D-065 (a), port 8600 (D-058), D-093.

## 2026-12-05: Phase 3 plan written (unattended run, branch `phase-3-plan`)

**Phase 3 plan written; next run builds Phase 3 on these defaults unless Shane changes a D-row.**

This run wrote a plan and built nothing: no product code, no change to `pyproject.toml`, `uv.lock` or CI.
**Nothing is deployed. Every provider is a fake. No API key, no network call, no live model call. Prices are
illustrative.** PR #5 (Phase 2) was open and unmerged (head `732cf79`, CI green), so `phase-3-plan` was cut from
`phase-2` and its draft PR is stacked on #5. It holds until #5 merges.

### What was written

| Path | What it is |
|---|---|
| `docs/switchyard/PHASE-3-PLAN.md` | The Phase 3 plan: 19 exit criteria (Y1 to Y19), the views and their provenance contract, changes to earlier modules (all additive), new modules, build order with files and acceptance, how the build stays offline, open items with defaults, "Not in Phase 3" |
| `docs/switchyard/DECISIONS.md` | Rows D-077 to D-095 (19 rows). No earlier row edited. Numbering starts at D-077, not D-076, because `main` already holds D-076 (D-077) |
| `docs/switchyard/PRD.md` | Three short annotations, each naming its row: 8.3 (D-086), 9 step 2 (D-088), 14 Phase 3 exit gate (D-081). No worked example, expected value or acceptance criterion changed |
| `NEXT.md` | This section |

### The choices that matter most

- **Every number carries its source** (D-081): one helper writes every digit into `<data data-src data-rule>`;
  a test fails on any visible digit without a source, and an independent derivation re-selects the lines and
  recomputes the value (Y3, Y4).
- **Unsettled holds become listable** (D-086): additive `explained_reserves` on `reconcile` and
  `allow_unsettled` on `daily_rows`, both off by default, so Phase 1 behaviour and tests are unchanged.
- **`sweep` writes a new file** (D-087), never in place, with a required `--now`.
- **`policy diff` exits 1 when a sample's route changes** (D-088); hand-worked PD-01 changes `support-reply`
  from `alder-medium` (18,000) to `alder-small` (1,800). Illustrative.
- **No new dependency** (D-079): standard-library HTML, no JavaScript, no template engine.
- **Build starts once #5 merges**; X20 and X21 carry as Phase 2 items (D-078).

### Gate (this run, docs-only branch)

See the pull request body for the exact output. `uv run pytest`: 574 passed (same as `phase-2`).

### Independent review

A fresh agent reviewed the plan: 6 must-fix, 9 should-fix, 6 nits. All were acted on (D-095). It did not
re-review the fixes.

### You:

- You: decide D-065 option (a) (a `tests/conftest.py` that turns off Hypothesis's local-constant pool) and
  merge #5. Phase 3 adds `src/` modules, which is exactly what made that test flaky; build step 1 measures it
  with a stub and stops if it goes red.
- You: skim `PHASE-3-PLAN.md` sections 2, 5.2 and 13. Change any default by adding a row that names it.
- You: the Phase 2 items stand: X20 and X21 (Yardstick, D-064), port 8600 (D-058), and the "Shane to confirm"
  rows (D-093).

## 2026-12-03: CI fix for PR #5 (unattended run)

- Cause: `test_generator_reaches_every_path[outage]` (`tests/invariants/test_generators_reach.py:79`) never reached `bad_request_attempt` in the full suite, because Hypothesis draws local-module literals and `server/mapping.py` shifted the derandomized examples (D-065); the outage profile reached that path only by a rare random window.
- Fix: `tests/invariants/runs.py` `specs()`: in 1 of 3 outage runs `cedar` answers `bad_request` for the whole run (D-075). No test, assertion or `src/` change.
- Gate (local): `uv sync --locked` 0; ruff + format 0; mypy 0; `pytest` 574 passed; example report 0.
- You: decide whether to also take D-065 (a) (turn off the local-constant pool) so `breaker_opened`'s 8% share stops depending on which modules load.

## 2026-12-02: Phase 2 built (unattended run, branch `phase-2`)

**Phase 2 (HTTP front) is built and tested offline. It is not closed: 19 of 22 exit criteria are met. Open:
X1 (one Phase 1 test is red for a reason outside the engine, D-065), X20 and X21 (Yardstick not readable here,
D-064).** Nothing is deployed. Every provider is a fake. There is no API key, no outbound call and no live model
call. The only socket is loopback, in one test. Prices are illustrative.

PR #3 (the plan) was merged on 2026-12-01. So `phase-2` was cut from `main` (`3d122bd`), and the draft PR
"switchyard: Phase 2 (HTTP front)" is based on `main`.

### What was built

| Path | What it is |
|---|---|
| `pyproject.toml`, `uv.lock` | `werkzeug==3.1.9` (D-048). `uv lock` added 2 packages, `werkzeug` and `markupsafe` (28 to 30 in the lock) |
| `src/switchyard/server/` | `tokenizer.py` (fake-4-chars), `mapping.py` (headers and body to the engine; float-free parsing; response bodies), `sinks.py` (JSON Lines, exclusive create), `wiring.py` (`build_gateway`), `app.py` (WSGI: `POST /v1/chat/completions`, `GET /healthz`), `serve.py` (127.0.0.1 only) |
| `engine.py`, `clock.py`, `breaker.py`, `ledger.py`, `models.py`, `config_io.py`, `cli.py` | The plan's section 6 changes: `serve_raw`/`serve`/`reject` returning `Served`; one lock for seen ids and traces; `on_trace`/`keep_traces`; `Clock.advance_to`; atomic `RetryBudget.take`/`give_back` and pruning; `Ledger(on_append=)`; `model_hint`; UTF-8 checks; `load_teams_file`, `load_scripts_file`; `switchyard serve` |
| `fixtures/teams/illustrative-teams.yaml` | Team budgets for `serve` (illustrative) |
| `tests/http/` (13 files), `tests/test_engine_phase2.py` | New tests. The only changed Phase 1 test file is `tests/invariants/test_sw09_fakes_only.py` (forbidden list grows, one exception) |
| `docs/switchyard/PRD.md` | 3.2 one sentence; 3.6 and 8.1 a `model_hint` row (D-072) |
| `docs/switchyard/DECISIONS.md` | D-063 to D-074 |
| `README.md`, `fixtures/README.md` | Status line; the teams file |

Not written: `examples/yardstick/switchyard-http-target.yaml` and `tests/http/test_yardstick_target.py` (D-064).

### Exit criteria

| # | Met? | Evidence |
|---:|---|---|
| X1 | **open** | ruff, format, mypy, `uv sync --locked` and the report step pass. pytest: `1 failed, 573 passed`. The failure is `test_generators_reach.py::test_generator_reaches_every_path[outage]` (D-065) |
| X2 | met | `git diff --exit-code main -- fixtures/cases fixtures/catalog fixtures/policy examples/provider-outage-report.md`: exit 0. `git diff main --stat -- tests/`: 1 modified (`test_sw09_fakes_only.py`), 14 added |
| X3 | met | `test_golden_http.py::test_sequential_case_is_byte_identical`, 14 parameters pass |
| X4 | met | `test_c07_overlapping_requests`: ledger byte-identical; 200, 429, 200 |
| X5 | met | `test_request_expectations_over_http`, `test_end_expectations_over_http` (14 each), `test_every_worked_example_is_covered` |
| X6 | met | `test_determinism_http.py`, 14 parameters |
| X7 | met | `test_app.py`: six statuses, 404/405 with no trace |
| X8 | met | `test_any_body_gives_exactly_one_trace` and `test_near_valid_requests_give_exactly_one_trace` (hypothesis), plus the hostile examples |
| X9 | met | `test_serve.py::test_refuses_any_other_host` (7 hosts), `test_loopback_smoke`; port in use leaves the directory empty |
| X10 | met | `test_sw09_fakes_only.py` (8 tests, including the lock-file and import-boundary checks) |
| X11 | met | `test_body_parse_creates_no_float`, `test_money_fields_in_every_response`, SW-07 |
| X12 | met | `test_budget_with_ten_calls_held` (10 accepted, 22 refused), `test_budget_holds_under_free_running_threads` (20 runs within 10 to 13) |
| X13 | met | `test_one_probe_in_flight` |
| X14 | met | `test_record_while_open` |
| X15 | met, with a caveat | `test_retry_grant_is_atomic` (10 runs). It cannot force the old race; the unit test `test_take_from_many_threads_grants_exactly_the_allowance` proves atomicity (D-074) |
| X16 | met | `test_duplicate_request_id_race`, 20 runs |
| X17 | met | `test_sinks.py`; `serve` exits 2 on an existing file (`test_serve.py`, `test_serve_cli.py`) |
| X18 | met | `test_tokenizer.py`; `test_normalized_twin_is_a_cache_hit` (3 pairs, no fake-control headers) |
| X19 | met | `test_sinks.py::test_no_message_text_on_disk` |
| X20 | **open** | No Yardstick target written (D-064) |
| X21 | **open** | Not run (D-059, D-064) |
| X22 | met | README status line, this section, D-063 to D-074 |

### Gate results (local, this run, final commit)

- `uv sync --locked`: exit 0, "Checked 29 packages" (uv counts the 30 locked packages minus the project itself).
- `uv run ruff check . && uv run ruff format --check .`: exit 0, "All checks passed!", "82 files already formatted".
- `uv run mypy`: exit 0, "Success: no issues found in 72 source files".
- `uv run pytest`: **exit 1, "1 failed, 573 passed"** (284 on `main`, all still passing except the one below).
  - FAILED `tests/invariants/test_generators_reach.py::test_generator_reaches_every_path[outage]`: `never reached: ['bad_request_attempt']`.
- Example report step: exit 0, no diff.
- CI on GitHub: see the pull request.

### The red test (D-065), in short

Hypothesis 6.170.15 takes literal constants from every loaded non-test module and mixes them into generated data.
The new server modules add constants, so the derandomized examples of this Phase 1 coverage test change, and the
outage generator no longer reaches one path. This is not an engine change:

- the same 2,000 generated runs give byte-identical traces (apart from `model_hint`), ledgers, breakers and cache
  sizes on `main` and on `phase-2`;
- `main` fails the same test when a module that holds only this branch's literals is imported;
- the independent reviewer reproduced both.

The test was not edited, skipped or loosened. Fixing it means changing how a Phase 1 test runs, so it is Shane's
call.

### Independent review

A fresh agent saw the repository, the plan and the diff, but not this run's reasoning. It reported:

- **1 must-fix**: the red test above. Left for Shane.
- **5 should-fix**:
  - The structured X8 property was added.
  - The 500 message was reworded.
  - The missing docs were written.
  - Repeated tags headers: D-066.
  - X15's limits: D-074.
- **5 nits**: recorded in D-074 or below.

The reviewer did not re-review these fixes.

### Not verified

- X20 and X21 (Yardstick).
- Whether the Yardstick `http` target can send the `X-Switchyard-*` headers and `max_tokens` (D-049).
- X15's HTTP test does not force the race it guards against (D-074).
- A failed file write inside `reserve` or `settle` leaves that attempt's breaker permit and retry grant unreturned (fail-stop).
- If `traces.jsonl` cannot be created after `ledger.jsonl` was, the empty ledger file stays behind.
- Growth that stays, as the plan says:
  - the seen-id set and the in-memory ledger grow with every request;
  - two identical requests in flight both miss the cache.
- `switchyard serve` with `SystemClock` was not run by hand. The loopback smoke test uses `FakeClock`.
- No load, throughput or latency was measured, and none is claimed.

### You:

- You: decide D-065 first. Pick (a), a `tests/conftest.py` that turns off Hypothesis's local-constant pool, or (b), explicit seeds or more examples in that one test. Add a row. Until then CI is red and merge-if-green will not merge this PR.
- You: give the next run read access to the Yardstick repository, or write `examples/yardstick/switchyard-http-target.yaml` yourself (D-064). Then run it against `switchyard serve` and paste the output here (X21).
- You: confirm port 8600 (D-058), and the earlier "Shane to confirm" rows (D-012, D-014, D-015, D-016, D-022, D-038).
- You: open PR #4 (`docs/claude-md-decisions`) adds a row numbered D-047, which already exists. Renumber it before merging.

## 2026-11-27: Phase 2 plan written (unattended run, branch `phase-2-plan`)

**Phase 2 plan written; next run builds Phase 2 on these defaults unless Shane changes a D-row.**

This run wrote a plan and built nothing: no product code, no change to `pyproject.toml` or `uv.lock`. **Nothing
is deployed. Every provider is a fake. No API key, no network call, no live model call. Prices are
illustrative.** Pull requests #1 (PRD and kickoff kit) and #2 (Phase 1) were merged on 2026-11-27; `main` was
`ac9e3de` when this run started.

### What was written

| Path | What it is |
|---|---|
| `docs/switchyard/PHASE-2-PLAN.md` | The Phase 2 plan: 22 exit criteria (X1 to X22), the HTTP contract, the changes to Phase 1 modules, new modules, build order, how the build stays offline, open items and their defaults, "Not in Phase 2" |
| `docs/switchyard/DECISIONS.md` | Rows D-047 to D-062 (16 rows). No earlier row was edited |
| `NEXT.md` | This section |

### The choices that matter most

- **HTTP library: Werkzeug, pinned `werkzeug==3.1.9`** (D-048). Compared with FastAPI 0.165.0 and Flask 3.1.3.
  Not yet added to `pyproject.toml`.
- **"Identical outputs" for the golden replay** (D-055): the 14 sequential cases must give byte-identical trace
  and ledger files through HTTP; `c07` is replayed with three real overlapping requests held by a test gate.
- **Four small engine changes for real concurrency** (D-056), guarded by "every Phase 1 test passes unedited".
- **`max_tokens` is required** (D-049) and **default port 8600 is a proposal** (D-058).

### Gate results (local, this run, on the docs-only branch)

- `uv sync --locked`: ok.
- `uv run ruff check .`: All checks passed!
- `uv run ruff format --check .`: 61 files already formatted (60 before this run; the new plan file is counted).
- `uv run mypy` (strict): Success: no issues found in 51 source files.
- `uv run pytest`: 284 passed.
- Example report drift step: no diff.
- CI on GitHub: see the pull request body.

### Independent review

One fresh agent saw only the repository, the PRD and the plan. It reported 6 must-fix, 14 should-fix and 12
nits. All 6 must-fix and all 14 should-fix were acted on. What was not changed, and why, is D-062.

### What could not be done or checked here

- The Yardstick repository was not in this session's scope, so its `http` target format was not read (D-059).
- The library comparison used a throwaway project that is not committed. Its package counts cannot be re-run
  from this repository.
- The reviewer did not re-review the fixes made after its report.
- Shane's port table could not be read (D-058).

### What is open

1. The "Shane to confirm" rows: D-012, D-014, D-015, D-016, D-022, D-038, and now D-058 (the port). Each has a
   default that stands; `PHASE-2-PLAN.md` section 12 lists them.
2. Exit criterion X21 (a real Yardstick run against the local gateway) may end up as a hand step.

### What the next run does: build Phase 2

Follow `docs/switchyard/PHASE-2-PLAN.md` section 9, on branch `phase-2` cut from `main`, one draft pull request
"switchyard: Phase 2 HTTP gateway (fakes only)". Step 1 re-reads `DECISIONS.md` for any row Shane changed and
reads Yardstick's `http` target format. Stop at the Phase 2 gate. Do not start Phase 3.

## Shane's hand steps

- You: read `docs/switchyard/PHASE-2-PLAN.md` sections 2, 3 and 5 first. They hold the exit criteria, the
  library choice and the HTTP contract.
- You: if you want FastAPI or Flask instead of Werkzeug, add a `DECISIONS.md` row that replaces D-048 before the
  build run.
- You: confirm or change port 8600 against your port table (D-058).
- You: say whether `max_tokens` may be required (D-049). If Yardstick's `http` target cannot send it, the build
  run will stop and ask.
- You: add the Yardstick repository to the build run's scope so it can read the `http` target format (D-059).
- You: answer D-038 and the earlier "Shane to confirm" rows (D-012, D-014, D-015, D-016, D-022) when you can.
  The build uses the defaults until you do.

## Earlier runs

### 2026-11-26: Phase 1 pure engines (unattended run, branch `kickoff`)

Kept as written at the time. Both pull requests it mentions have since been merged.

Shane was away (Thanksgiving). This run built Phase 1 on branch `kickoff`, cut from `prd`, and opened one draft
pull request, "switchyard: Phase 1 (pure engines)", against `prd`. Not merged, not marked ready. **Nothing is
deployed. Every provider is a fake. No API key, no network call, no live model call. Prices are illustrative.**

#### What was built

| Path | What it is |
|---|---|
| `pyproject.toml`, `uv.lock` | Python 3.12, uv; pins copied from Yardstick `710c604` (pydantic, typer, pyyaml; pytest, hypothesis, ruff, mypy, types-PyYAML) |
| `.github/workflows/ci.yml` | Yardstick's `check` job shape: `uv sync --locked`, ruff, ruff format, mypy, pytest, example-report drift check |
| `fixtures/catalog/`, `fixtures/policy/` | The illustrative catalog (PRD 3.3) and policy (PRD 3.4, 3.5) |
| `fixtures/cases/` | 15 golden cases covering WE-01 to WE-30 |
| `src/switchyard/` | money, clock, canonical, models, config_io, routing, breaker, ledger, budget, cache, providers (fake only), engine, trace (reconcile), report, cases, cli |
| `tests/` | unit tests per module, `golden/` (every worked example), `invariants/` (SW-01 to SW-09 plus a test that the generators reach every path) |
| `examples/provider-outage-report.md` | Daily report written by `switchyard report` from c02; CI fails if it drifts |

#### Gate results (local, this run)

- `uv sync --locked`: ok (27 packages checked).
- `uv run ruff check .`: All checks passed!
- `uv run ruff format --check .`: 61 files already formatted (60 before this run; the new plan file is counted).
- `uv run mypy` (strict): Success: no issues found in 51 source files.
- `uv run pytest`: 284 passed. All 30 worked-example tests pass (30/30). No expected value was edited.
- CI on GitHub: see the pull request body.

#### What is open

1. Shane's review of the PRD pull request (#1), then of the Phase 1 pull request.
2. New decision rows D-034 to D-046. D-038 (the AC-C2 wording) is marked "Shane to confirm".
3. The earlier "Shane to confirm" rows: D-012, D-014, D-015, D-016, D-022 (build-log number, license).
4. Review items not done, listed in the pull request: retry-budget lists are never pruned; WE-18's downgrade
   models and WE-27's re-store time are asserted only in unit tests, not in the case files.

#### What the next run does: Phase 2 (only after Shane says so)

Write `docs/switchyard/PHASE-2-PLAN.md` first (HTTP framework choice and pin as a decision row), then the HTTP
front on `127.0.0.1` per `IMPLEMENTATION_PLAN.md`. The 15 golden cases must replay through HTTP unchanged.
