# NEXT: Switchyard

## 2026-12-30: pre-merge review of PR #11 (scheduled run, branch `phase-2-yardstick`, not merged)

A fresh review agent read the whole diff and found nothing that blocks merging: no golden or expected value edited,
no secret, every provider still a fake. **Nothing is deployed.** Fixed here:

- `run-demo.sh` treated a crash in gate 2 as the expected failure, and an empty run as a result. Both now exit 1 (D-143).
- A stopped script left its gateway running on 8600; a Yardstick clone with edited source was accepted; the headers
  overstated "no network call". Fixed in both scripts (D-144).
- CI did not notice a loosened gate file or a changed suite expectation. 17 new tests (D-145).
- README, EXEC_BRIEF, WRITEUP and RELEASE_NOTES said "not yet merged", false on merge (D-146).

**What the demo does not do:** it applies no route. It starts a throwaway gateway on each policy file and reports
whether the change would pass two gates, so there is no gate to bypass and none that blocks a real change.

### Gate (on the final tree)

`uv sync --locked` exit 0; `ruff check .` exit 0; `ruff format --check .` exit 0, 123 files; `mypy` exit 0, 103 source
files; `pytest` exit 0, **762 passed** (745 before); example report and example views unchanged. CI: see the PR.

### Not verified

- **The edited scripts have not been run against Yardstick itself.** No clone was in this run's scope. They were run with
  the real gateway and a stand-in Yardstick: every line Switchyard itself prints matched `transcript.txt`, except the
  request counts, because the stand-in sends one request instead of six.
- The committed transcript and run files are the 2026-12-24 ones, unchanged.

### You:

- You: merge PR #11 if you agree. That closes Phase 2.
- You: run `bash examples/yardstick/run-demo.sh /path/to/yardstick > /tmp/t.txt` once and
  `cmp /tmp/t.txt examples/yardstick/transcript.txt`. The clone must be clean and at `49756c3`.
- You: the D-136, D-135 and `CLAUDE.md` items under 2026-12-24 below are still yours.

## 2026-12-24: Phase 2 X20 and X21 met (scheduled run, branch `phase-2-yardstick`)

**X20 and X21 are met on this branch; Phase 2 closes when its draft pull request merges.** Shane's go: chat
2026-12-24, "Yardstick + Switchyard demo" (D-133). **Nothing is deployed. Every provider is a fake returning
canned text, so a Yardstick run over them measures the wiring, cost and latency numbers, not answer quality.
Prices and latencies are illustrative. No API key, no network call beyond 127.0.0.1, no live model call.** No
connector was called; GitHub only through `gh api`. Nothing was changed in the Yardstick repository.

### Built

| Path | What it is |
|---|---|
| `examples/yardstick/switchyard-http-target.yaml` | Yardstick `http` target for the gateway on 127.0.0.1:8600, written from `src/yardstick/adapters/http.py` at `49756c3` |
| `examples/yardstick/suite-reply-draft.yaml`, `gate-wiring.yaml`, `gate-latency-rise.yaml`, `header-values.txt` | Six synthetic items (wiring scorers only); a gate that passes and a gate that fails; the four routing header values (not secrets) |
| `examples/yardstick/run-demo.sh`, `serve_fake_clock.py`, `transcript.txt`, `runs/` | The repeatable demo (fake clock, D-138), its committed output and run files |
| `examples/yardstick/run-serve-cli.sh`, `serve-cli-output.txt` | The same target against the `switchyard serve` command itself (real clock) |
| `tests/http/test_yardstick_target.py` | 8 tests: X20 (paths and Yardstick's types against a live gateway on 127.0.0.1), the demo's drift check (D-140) |
| PRD section 9, README, `docs/DEMO.md` (Stop 5), `RELEASE_NOTES.md`, `WRITEUP.md`, `EXEC_BRIEF.md`, `demo.py` closing line | Docs for what is now built; PRD section 9 corrected on `cost_usd` and given a per-step status |

### Exit criteria

| # | Met? | Evidence |
|---|---|---|
| X20 | met | `tests/http/test_yardstick_target.py` in the suite (CI `check` job); every path the target names exists with the type Yardstick reads, in real responses under both policies |
| X21 | met | `run-serve-cli.sh`: the target run against `switchyard serve` on this machine, command and output below; plus the deterministic demo below |

### Decided (D-133 to D-142)

- D-064 answered (D-135): Yardstick sends the four headers, but only from environment variable **names**; the
  scripts pass the four non-secret values to the Yardstick process only. `max_tokens` goes as `$input.max_tokens`
  (an integer). D-049 unchanged.
- **New finding (D-136):** Yardstick refuses the gateway's string `cost_usd` (a run fails with exit 2), so cost is
  unmapped and recorded as an integer `cost_micro` field. Cost cannot be gated yet; the demo gates on latency.
- Demo direction is an upgrade (D-137); fake-clock launcher outside `src/` (D-138); X20 over a loopback socket
  (D-139); drift check as a test, no workflow edit (D-140); docs (D-141); review (D-142).

### Independent review (model "fable", fresh agent)

1 must-fix, 6 should-fix, 8 nits; no dishonesty found; the transcript reproduced byte for byte. All fixed except
S6 (Shane's): see D-142. The main fix: both scripts printed a wrong transcript and exited 0 when port 8600 was
taken; they now exit 2, and `run-demo.sh` exits 1 unless every step gives its expected exit code. The reviewer
did not re-review the fixes.

### Gate (on the final tree)

`uv sync --locked` exit 0; `ruff check` "All checks passed!"; `ruff format --check` "122 files already
formatted"; `mypy` "Success: no issues found in 102 source files"; `pytest` **745 passed** (main `bf88025`: 737);
example report drift exit 0; example views drift clean. `run-demo.sh` twice: exit 0 both, stderr empty, `cmp`
exit 0. Busy port: both scripts exit 2 with an error. CI: see the pull request.

### Transcript: `bash examples/yardstick/run-demo.sh /home/claude/yardstick` (Yardstick `49756c3`)

```text
# Yardstick gating a Switchyard route change (fakes only)
Fake providers returning canned text, illustrative prices. Not deployed.
This measures the wiring, cost and latency numbers, not answer quality (PRD section 9).
Yardstick: shanelabountyai/yardstick at 49756c3faf1cdb0bf2a161418e76d9274162fa78
Gateway: switchyard.server.serve.serve on 127.0.0.1:8600 with a fake clock (D-138)
Below, `yardstick` means: env SWITCHYARD_TEAM=support SWITCHYARD_APP=helpdesk SWITCHYARD_USE_CASE=reply-draft SWITCHYARD_TASK_CLASS=draft uv run --quiet --project <yardstick clone> yardstick

## 1. The route change: support-reply moves from [economy, standard] to [standard, premium] (exit 1 = a route changed)
$ uv run --quiet switchyard policy diff fixtures/policy-diff/illustrative-policy-cheaper.yaml fixtures/policy/illustrative-policy.yaml --catalog fixtures/catalog/illustrative-catalog.yaml --requests fixtures/policy-diff/illustrative-requests.yaml
Fake providers, illustrative prices. Not deployed.

# Policy diff

Every sample request is routed under the OLD and the NEW policy with the same illustrative catalog.
Worst cases are µUSD for one attempt. The bound is `max_attempts` times the effective
`max_cost_micro`, in µUSD.

- `config_version` before: `sha256:03a6e925b9f7ad84108c5910afd8cd4f38ead2333e60b2d2e2bdd6667ae204bf`
- `config_version` after: `sha256:8162d211b7cbfb1fbd51021547819ad895fd82f841a9d212fe7900ce83e27f46`
- Applying NEW changes `config_version`, so every cache entry stops matching (PRD 7.1).

## Rules

- added: none
- removed: none
- changed: `support-reply`

## Samples

| request | changed | rule before | rule after | chain before | chain after | planned before | planned after | worst case before | worst case after | change | bound before | bound after |
|---|---|---|---|---|---|---|---|---:|---:|---:|---:|---:|
| PD-01 | yes | support-reply | support-reply | [alder-small, birch-small, alder-medium] | [alder-medium] | alder-small | alder-medium | 1800 | 18000 | 16200 | 60000 | 60000 |
| PD-02 | no | support-triage | support-triage | [alder-small, birch-small] | [alder-small, birch-small] | alder-small | alder-small | 120 | 120 | 0 | 1500 | 1500 |

1 of 2 sample(s) changed rule or chain.
[exit 1]

## 2. Gateway with the OLD policy (fixtures/policy-diff/illustrative-policy-cheaper.yaml)
gateway ready: {'fakes_only': True, 'illustrative': True, 'status': 'ok'}

## 2a. Run the suite through it
$ yardstick run -s examples/yardstick/suite-reply-draft.yaml --http examples/yardstick/switchyard-http-target.yaml --target-name support-reply --no-git --fixed-clock 2026-12-24T00:00:00Z -o yardstick-demo-output/runs/old.json
sha256:e4706035a8eba1ee  switchyard-reply-draft  6/6 passed  -> yardstick-demo-output/runs/old.json
[exit 0]
--- gateway log (old) ---
Fake clock from 2026-12-01T00:00:00.000Z (examples/yardstick/serve_fake_clock.py; D-138)
Fake providers and illustrative prices only. Listening on 127.0.0.1 only. Not for deployment.
Listening on http://127.0.0.1:8600  (fake controls off)
--- gateway exit 0; 6 trace lines, 12 ledger lines ---
yardstick-demo-output/runs/old.json: models ['alder-small']; cost_micro per item [36, 36, 36, 35, 36, 35]; total 214 µUSD (illustrative)

## 3. Pin the old route's run as the baseline
$ yardstick baseline pin yardstick-demo-output/runs/old.json --baselines-dir yardstick-demo-output/baselines
pinned sha256:e4706035a8eba1ee -> yardstick-demo-output/baselines/switchyard-reply-draft__support-reply.json
[exit 0]

## 4. Gateway with the NEW policy (fixtures/policy/illustrative-policy.yaml)
gateway ready: {'fakes_only': True, 'illustrative': True, 'status': 'ok'}

## 4a. Run the same suite through it
$ yardstick run -s examples/yardstick/suite-reply-draft.yaml --http examples/yardstick/switchyard-http-target.yaml --target-name support-reply --no-git --fixed-clock 2026-12-24T00:00:00Z -o yardstick-demo-output/runs/new.json
sha256:b53904d9c950e16c  switchyard-reply-draft  6/6 passed  -> yardstick-demo-output/runs/new.json
[exit 0]
--- gateway log (new) ---
Fake clock from 2026-12-01T00:00:00.000Z (examples/yardstick/serve_fake_clock.py; D-138)
Fake providers and illustrative prices only. Listening on 127.0.0.1 only. Not for deployment.
Listening on http://127.0.0.1:8600  (fake controls off)
--- gateway exit 0; 6 trace lines, 12 ledger lines ---
yardstick-demo-output/runs/new.json: models ['alder-medium']; cost_micro per item [356, 352, 354, 348, 352, 350]; total 2112 µUSD (illustrative)

## 5. Compare old and new
$ yardstick compare yardstick-demo-output/runs/old.json yardstick-demo-output/runs/new.json
metric                                      A                B         change
pass_rate                              100.0%           100.0%        ±0.0 pt
mean_score                             100.0%           100.0%        ±0.0 pt
latency_p50_ms                         400 ms           900 ms        +500 ms
latency_p95_ms                         400 ms           900 ms        +500 ms
cost_total_usd                   not reported     not reported            n/a
cost_per_item_usd                not reported     not reported            n/a
rate:field-equals                      100.0%           100.0%        ±0.0 pt
rate:regex                             100.0%           100.0%        ±0.0 pt
newly failing: -
newly passing: -
[exit 0]

## 6. Gate 1 (wiring, p95 latency ceiling 3000 ms): expected to pass
$ yardstick gate yardstick-demo-output/runs/new.json -c examples/yardstick/gate-wiring.yaml --baselines-dir yardstick-demo-output/baselines
PASS    pass_rate                    ok
PASS    latency_p95_ms               ok
gate PASSED
[exit 0]

## 7. Gate 2 (p95 latency may rise at most 100 ms over the baseline): expected to fail
$ yardstick gate yardstick-demo-output/runs/new.json -c examples/yardstick/gate-latency-rise.yaml --baselines-dir yardstick-demo-output/baselines
PASS    pass_rate                    ok
FAIL    latency_p95_ms               rose 500 ms (max 100 ms)
gate FAILED
[exit 1]

Done. Run files and baselines are under yardstick-demo-output/. Fakes only: no claim about answer quality.
```

### X21 evidence: `bash examples/yardstick/run-serve-cli.sh /home/claude/yardstick`

```text
# Yardstick http target against the switchyard serve command (real clock; fakes only)
Fake providers returning canned text, illustrative prices. Not deployed.
This measures the wiring, cost and latency numbers, not answer quality (PRD section 9).
Yardstick: shanelabountyai/yardstick at 49756c3faf1cdb0bf2a161418e76d9274162fa78
$ uv run switchyard serve --catalog fixtures/catalog/illustrative-catalog.yaml --policy fixtures/policy/illustrative-policy.yaml --teams fixtures/teams/illustrative-teams.yaml --data-dir yardstick-demo-output/serve-cli/data
$ env SWITCHYARD_TEAM=support SWITCHYARD_APP=helpdesk SWITCHYARD_USE_CASE=reply-draft SWITCHYARD_TASK_CLASS=draft uv run --project <yardstick clone> yardstick run -s examples/yardstick/suite-reply-draft.yaml --http examples/yardstick/switchyard-http-target.yaml --target-name support-reply --no-git -o yardstick-demo-output/serve-cli/run.json
sha256:28f8b0ba55baad62  switchyard-reply-draft  6/6 passed  -> yardstick-demo-output/serve-cli/run.json
[yardstick run exit 0]
--- switchyard serve output ---
Fake providers and illustrative prices only. Listening on 127.0.0.1 only. Not for deployment.
Listening on http://127.0.0.1:8600  (fake controls off)
--- switchyard serve exit 143 (stopped with SIGTERM, which ends the process: 143 is expected) ---
reply-01 passed alder-medium latency_ms=900 (real clock over a fake latency) cost_micro=356 (illustrative)
reply-02 passed alder-medium latency_ms=900 (real clock over a fake latency) cost_micro=352 (illustrative)
reply-03 passed alder-medium latency_ms=900 (real clock over a fake latency) cost_micro=354 (illustrative)
reply-04 passed alder-medium latency_ms=901 (real clock over a fake latency) cost_micro=348 (illustrative)
reply-05 passed alder-medium latency_ms=901 (real clock over a fake latency) cost_micro=352 (illustrative)
reply-06 passed alder-medium latency_ms=900 (real clock over a fake latency) cost_micro=350 (illustrative)
```

### Not verified

- A machine other than this container; Shane's own run of the scripts.
- No CI step runs Yardstick; the full byte comparison of the transcript is local only (D-140).
- The reviewer did not re-review its fixes.

### Open

- Cost gating needs D-136 (d) or (e).
- PRD section 9 step 1 (`eval` blocks), step 2 in CI, pinning on merge, and the `min_tier` rule stay a design.

### You:

- You: review the draft PR; it is a draft by this run's instructions, so mark it ready to let merge-if-green (D-076) apply.
- You: run `bash examples/yardstick/run-demo.sh /path/to/yardstick` once yourself and `cmp` with `examples/yardstick/transcript.txt`.
- You: choose D-136 (cost): keep, Yardstick accepts a decimal string, or the gateway adds a JSON-number field.
- You: confirm D-135 (headers passed as per-process environment values) reads right against "no environment variables".
- You: update `CLAUDE.md`'s "PRD section 9 describes a design (not built)" line (D-142, S6); the run does not edit the rules.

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

- **Merge order conflict: resolved.** Shane asked for #9 to be merged; it merged 2026-12-08 as `d54ed2d`. `main`
  was then merged into this branch (no force-push) and `docs/switchyard/DECISIONS.md` keeps D-117 to D-132 in
  order.
- X20 and X21 (Phase 2, Yardstick) wait on D-128.

### You:

- You: review and merge the closure PR (#10); it is a draft, so merge-if-green (D-076) needs it marked ready.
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
