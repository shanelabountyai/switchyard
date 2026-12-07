# LinkedIn drafts: Switchyard

**Drafted, unposted.** Two drafts for Shane to edit. Each is built on one decision row and uses only numbers the
demo prints (`examples/demo-transcript.txt`). Switchyard is a sample build on fake providers with illustrative
prices; it is not deployed and has no users or clients. Read each out loud before posting; change anything that
does not sound like you. The career sentence in draft 2 is yours to confirm or cut.

## Draft 1: the retry budget (D-010)

When a provider starts failing, the worst thing your apps can do is what they were told to do: retry.

Every app retries on its own, and they retry in step, so the provider that was struggling gets more traffic, not
less.

I built a small test of it. Switchyard is a sample
LLM gateway I wrote on fake providers, and one decision in it is a per-provider retry budget: retries are
allowed only as a share of first attempts in a recent window, with a circuit breaker behind it.

In the scripted outage, one fake provider fails every call for 20 seconds. Five requests arrive during it. With
"retry once" on every request, that is 10 calls to the failing provider. With the budget and the breaker, it is
5, and none at all while the breaker is open. Every request is still served by the fallback.

It's a demo with fake providers, so it shows the logic under scripted conditions, not real-world behaviour. But the decision is the part
I'd want any team to make on purpose: who is allowed to retry, how often, and who decides.

How does your stack stop a slow provider from turning into a retry storm?

#llmops #platformengineering #reliability #aiengineering

## Draft 2: every number cites its line (D-081)

The fastest way to lose a finance reviewer is a dashboard number nobody can trace.

I've spent a lot of my career getting marketing spend into a shape finance would sign off on. The lesson that
stuck: a total is only as good as your ability to point at the lines under it.

So when I built the admin views for Switchyard, a sample LLM gateway on fake providers, I made one rule: every
number on a page carries a reference to the ledger or trace lines it came from, and a test recomputes each one
independently. A page with a number that has no source fails the test suite in CI.

In the demo's outage case that means 650 µUSD of (illustrative) spend across 22 ledger entries, every figure
carries the references to the entries behind it, and each attempt on a request's page links to the two ledger
entries that reserved and settled it. When the traces and the ledger don't add up, every page says so in a banner instead
of hiding it.

It's a portfolio build, not a product. But I'd make the same rule for any AI cost report: if a number can't
point at its source, it doesn't ship.

What's the one number in your AI spend reporting you'd most like to be able to trace?

#finops #aigovernance #marketingoperations #llmops
