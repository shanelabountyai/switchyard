# Switchyard demo

Offline, from a clean clone; ten minutes is the plan's target, not a measurement. **Fake providers, illustrative
prices. Not deployed.** Every number below was printed by `uv run switchyard demo --out demo-output` on
2026-12-05, or is simple arithmetic on printed numbers (such as 7900 + 120 = 8020). The output is in
[`examples/demo-transcript.txt`](../examples/demo-transcript.txt), which `tests/test_demo.py` regenerates and
compares byte for byte. Amounts are µUSD (1 USD = 1,000,000 µUSD); times are milliseconds after the case start.

Each stop says what to look at, what it shows, and what verifies it.

## Stop 0: run it

```sh
git clone https://github.com/shanelabountyai/switchyard
cd switchyard
uv sync --locked
uv run switchyard demo --out demo-output
```

The first line is `Fake providers, illustrative prices. Not deployed.`; the last block says `4 of 4 beats ok;
74 files written under demo-output`. Exit code 0.

Verified by: `tests/test_demo.py::test_demo_runs_every_beat`; the clean-clone run in the Phase 4 pull request,
with the demo step inside a network namespace that has no route out.

## Stop 1: a provider outage (`c02-provider-outage`)

`alder` answers `server_error` to every call that starts in the first 20 s. Team `support` sends the same triage
request six times; the chain is `alder-small`, then `birch-small`. Read the six request blocks in order:

1. `r1` at t=0: `alder-small` fails, the retry budget allows one retry, it fails again, `per_request_retry_limit`
   stops a second retry, `birch-small` serves. Cost 112.
2. `r2` at t=1000: one failure, then `no retry (retry_budget_exhausted)`: the retry budget allows one retry per
   window here and `r1` used it. `birch-small` serves.
3. `r3` at t=2000: the fourth failure in the window opens the breaker (`alder breaker OPENS` at t=2050).
4. `r4` at t=3000: `skip alder-small: alder breaker is open, no attempt, no ledger entry`. Its ledger lines are
   only seq 15 and 16, both for `birch-small`.
5. `r5` at t=13000: 10 s later one probe is allowed; it fails and the breaker reopens.
6. `r6` at t=24000: the outage is over; the probe succeeds and `alder breaker CLOSES` at t=24400. Cost 90.

Totals: 6 requests, 11 attempts (5 failed), 650 µUSD, 22 ledger entries, both breakers closed at the end, and
`reconcile: traces add up exactly to the ledger`. The closing line counts 5 calls to `alder` from the 5 requests
sent during the outage, where retrying each once would have made 10 (PRD section 5.5).

Look at: `demo-output/c02-provider-outage/views/breakers.html` (the timeline), `traces/T000003.html` (the breaker
opening), `traces/T000004.html` (the skip), `ledger.html#L15`.

Verified by: `tests/test_demo.py::test_every_case_matches_its_golden_file` and `test_key_outcomes_are_printed`
(values read from `fixtures/cases/c02-provider-outage.yaml`, WE-06 to WE-11 and WE-30);
`tests/golden/test_worked_examples.py`.

## Stop 2: a budget limit (five cases)

Each case states its team limits and opening balance, then the request. Limits are µUSD per calendar month,
illustrative.

1. `c04-budget-soft-limit` (soft 8000, hard 10000, `deny`, opening 7900): the 120 reserve takes committed to
   8020, over the soft limit. It is flagged `soft_limit_crossed` and served. Spent ends 7990. A soft limit never
   blocks.
2. `c05-budget-hard-deny` (opening 9950): `budget refused alder-small: reserve 120 on top of spent 9950 + held 0
   is over the ceiling 10000; no ledger entry`. Status `denied_budget`. The ledger holds only the opening
   adjustment.
3. `c08-budget-downgrade` (`downgrade`, opening 9000): the `alder-medium` reserve of 4800 is refused; the
   downgrade chain `[alder-small, birch-small]` follows; `alder-small` serves for 440. Flags `downgraded`,
   `soft_limit_crossed`; cache `miss` and nothing stored.
4. `c09-budget-downgrade-denied` (opening 9700): 4800, 480 and 600 are each refused; `denied_budget`.
5. `c10-budget-allow-flag` (team `research`, `allow_with_flag`, cap 2000, opening 9950): `r1` reserves 360 to
   10310, over the hard limit and under the 12000 ceiling, flagged `over_hard_limit`; `r2` would reach 12030 and
   is refused. Spent ends 10270.

Look at: `demo-output/c10-budget-allow-flag/views/budgets.html` (the ceiling, and the counts of reserves above
each limit), `demo-output/c08-budget-downgrade/views/traces/T000001.html` (the refusal and the downgrade chain).

Verified by: `tests/test_demo.py::test_every_case_matches_its_golden_file` (WE-14, WE-15, WE-18, WE-19, WE-20,
WE-21) and `test_key_outcomes_are_printed` (every `budget_refused` amount in the case files appears in the
output).

## Stop 3: an exact cache hit (`c13-cache-exact`)

Team `research` has the cache on with a 60000 ms TTL and sends the same request four times.

1. `r1` at t=0: `cache miss`, `alder-small` serves for 320 and the answer is stored at t=400.
2. `r2` at t=5000: the content has two trailing spaces, which normalization removes, so the key matches:
   `cache hit`, `served from cache: no attempt, no ledger entry, avoided 320 µUSD`.
3. `r3` at t=60399: age 59999, still a hit.
4. `r4` at t=60400: age 60000 is not under 60000, so a miss; it is served and stored again.

Spent 640, 4 ledger entries (two reserves, two settles), 1 cache entry at the end. `avoided` is an estimate and
is not in the ledger.

Look at: `demo-output/c13-cache-exact/views/traces/T000002.html` and `daily.html`.

Verified by: `tests/test_demo.py::test_key_outcomes_are_printed` (hits and `avoided_micro` read from the case
file, WE-24 to WE-27).

## Stop 4: a route change (`switchyard policy diff`)

The proposed policy `fixtures/policy-diff/illustrative-policy-cheaper.yaml` differs from the current one in one
line: rule `support-reply` lists tiers `[economy, standard]` instead of `[standard, premium]`.

- `PD-01 (CHANGED)`: planned `alder-medium` to `alder-small`; worst case of one attempt 18000 to 1800 µUSD (change
  -16200, illustrative). Its chain grows from `[alder-medium]` to `[alder-small, birch-small, alder-medium]`.
- `PD-02 (unchanged)`: the triage request still plans `alder-small` at 120.
- `config_version` changes, so every cache entry stops matching.

Run as a CI step, `switchyard policy diff` exits 1 here, which means "a route changed; a person looks". It says
nothing about whether answers got worse. PRD section 9 describes gating such a change on a Yardstick run; Stop
5 runs that gate by hand, on fakes.

Look at: `demo-output/policy-diff/policy-diff.md`.

Verified by: `tests/test_demo.py::test_key_outcomes_are_printed` (18000 is WE-03's reserve in
`fixtures/cases/c01-routing-basics.yaml`; 1800 is asserted by `tests/test_policy_diff.py`); exit code 1 by
`tests/test_cli_phase3.py`.

## Stop 5: Yardstick gates a route change (by hand, on fakes)

This stop needs a clone of [Yardstick](https://github.com/shanelabountyai/yardstick) at commit
`49756c3faf1cdb0bf2a161418e76d9274162fa78`; the script refuses any other. From this repository's root:

```sh
bash examples/yardstick/run-demo.sh /path/to/yardstick > /tmp/yardstick-transcript.txt
cmp /tmp/yardstick-transcript.txt examples/yardstick/transcript.txt   # exit 0: same output as committed
```

It runs the same route change in the other direction from Stop 4: `support-reply` moves from
`[economy, standard]` (plans `alder-small`) to `[standard, premium]` (plans `alder-medium`).

- Old policy: the six synthetic items pass, each answered by `alder-small` in 400 ms (illustrative). Pinned as
  the baseline for suite `switchyard-reply-draft`, target `support-reply` (the rule id, as PRD section 9 step 3).
- New policy: the same six pass, answered by `alder-medium` in 900 ms; costs rise from 214 to 2112 µUSD for the
  six (illustrative, from the run file's `cost_micro` field).
- `gate-wiring.yaml`: `PASS`, exit 0. `gate-latency-rise.yaml`: `FAIL latency_p95_ms rose 500 ms (max 100 ms)`,
  exit 1.

The providers are fakes returning canned text, so this measures the wiring, cost and latency numbers, not answer
quality. Yardstick prints cost as "not reported": it needs a number at `cost_usd` and the gateway sends a string
(D-136). The gateway is started with a fake clock so latencies are exact (D-138);
`examples/yardstick/run-serve-cli.sh` runs the same target against `switchyard serve` itself, where a latency
can be a millisecond over.

Look at: `examples/yardstick/transcript.txt`, `yardstick-demo-output/runs/`.

Verified by: `tests/http/test_yardstick_target.py` (the target's paths and types against a live gateway on
127.0.0.1, the committed run files against a replay, the transcript's numbers against the run files).

## Stop 6: check the claims yourself

- Same output twice: run the demo into two empty folders and compare; `tests/test_demo.py::test_demo_is_deterministic`
  does exactly that for the output and every file.
- Every file the demo names exists: `tests/test_demo.py::test_every_named_file_exists`.
- No network: `tests/test_demo.py::test_demo_is_offline` replaces every outbound socket call with one that raises
  and checks no server module loads. SW-09 (`tests/invariants/test_sw09_fakes_only.py`) scans `src/` for network
  imports.
- The whole suite: `uv run pytest`.
