# What reached the user?

## Historical baseline, 2026-12-19 UTC

Read-only GitHub sample from Pegs and Jokers at the audit cutoff. There were 21 commits on the returned default-branch history, 23 PRs (20 merged, three open) and 53 Android workflow runs (32 pull request, 21 push). Of those runs 46 passed, six failed and one was cancelled. These include unrelated work and different heads. They cannot be used as a task success rate.

| Evidence | What happened | Interpretation |
|---|---|---|
| #3, #7–#12 | An open branch already touched MainActivity. Setup, UI, session and online work landed separately. | Useful components could accumulate while the default launcher still showed build information. Inspect active branches read-only before duplicating work. |
| #13 and #14 | Each merged one Markdown file. Both reported missing launcher source. The second explicitly describes the truncated path list and edit restriction. Both corresponding workflow runs passed. | Two consecutive feedback PRs, two green head checks and zero launcher fixes. Their creation-to-update run intervals total 313 seconds, including queue time. A blocked report should update the task without a delivery PR. |
| #15, #16, #17 | A controller and test landed. #16 failed manifest lint. #17 used the same base and replaced BuildInfoScreen with GameApp in MainActivity. | Differentiate a real build defect from a stale relay reference. #17 merged about 36 hours after #13 opened. That interval includes unknown idle time. |
| #18–#23 | Architecture documentation, rules, startup, rendering, pass-and-play and visual work followed. | Count documentation against its own objective. The latest visual diff and CI cannot establish device playability. |

The private repository locator and exact revision are omitted. With authorized access, reconstruct the sample from the default-branch history, pull requests through #23, their files and workflow runs through the final #23 check at the audit cutoff. Deduplicate by run ID and retain attempt numbers. Join head SHA to PR head, distinguish push from pull_request, inspect the actual diff. Reruns, later PR edits and expired logs can change results.

No live project database or provider statement was read. Per-task turns, repeated prompts, old approval order, token and quota use, API calls, operator time and device results remain unknown. The two reports support a context failure. They cannot establish how many retries occurred or whether native execution would have been faster.

## Controlled comparison

On approved disposable copies only, freeze a synthetic equivalent of the pre-fix source tree at a recorded commit. Give both arms the same goal, acceptance script, tool budget, model, account class and fresh session. Compare current relay edits with default context against existing Codex Cloud push with a verified checkout. Start with one paired exploratory trial after owner approval. Randomize arm order, isolate caches and report warm runs separately. Use simulated runs for all other validation first. One pair can expose setup costs, regressions and measurement gaps. It cannot estimate run-to-run variance or establish general savings. Propose additional live pairs only if the result justifies them and obtain separate authorization. Vary model or indexing only in later experiments. Stop at 60 minutes or ten turns per arm and record capped failures.

Require a debug APK from the exact head. Install on a clean, offline test profile, launch from the icon, start a local match, verify hand and board, play a legal move and assert the expected turn including extra turns. Rotate and return, check for crashes. Preserve a sanitized screenshot and assertion report linked to artifact digest. A second reviewer scores the same checklist blind to arm. No game PR, release or live pilot is authorized here.

| Additional fixture | Perturbation and pass condition |
|---|---|
| Empty app | Create one screen with a counter. Launch and increment. |
| Existing defect | Seed an off-by-one in a fixture. Red test turns green with adjacent boundaries covered. |
| Cross-file change | Add an optional field through server, storage and client. Old clients still read it and new clients round-trip it. |
| Android redesign | Apply fixed reference spacing at two widths. Compare approved screenshots and tap targets. |
| CI diagnosis | Seed a lint error. Preserve first diagnostic and fix without workflow changes. |
| Interrupted turn | Drop transport after acknowledgement. Reconcile one result or pause without resubmission. |
| Restart | Kill between publish and local save. Recover one branch and PR with feedback intact. |
| Failover | Simulate a quota window before start. Transfer once to an allowed compatible seat, then stop on second failure. |
| Concurrency | Queue two independent projects and a conflicting edit. Both advance, conflicting writers serialize. |

## Measurement contract

Persist a sanitized row per attempt keyed by project alias, objective revision, task, attempt, operation, base/head, provider version, requested/effective/confirmed model, run/attempt and artifact digest. Use monotonic stage timers and UTC correlation. Join autopilot_turns, commands, events and builds to GitHub IDs. Add counters for context reads, bytes, API methods, retries by cause, manager/reviewer turns, interventions and acceptance outcomes. Sample cgroup CPU time, peak memory, free disk and active leases every five seconds. Never save raw prompts or credentials in benchmark logs.

Report accepted objectives per elapsed hour and interventions per acceptance first. Also report first executable diff and first functioning build latency, terminal successes and functional passes over all starts, failed attempts, recovery successes over injected faults, CI runs and time waiting for CI, approval and errors separately. Divide total turns and resource use including failures by accepted objectives. With zero acceptances report the numerator and no ratio. Split input, cached subset, output and reasoning by provider coverage. Measure subscription windows separately only when attributable. Missing is unknown.

Append dated Markdown results here with fixture SHA, arm, environment, sample size, median and range, failures and evidence links. Separate simulated, hosted and device runs. Proposed gate for expansion is equal or better acceptance, no provenance or diagnostic regressions and at least 20% lower median time or turns per accepted objective without increased human interventions. Repeat a close result before changing defaults.

## Phase 0 regression result

The automated launcher fixture runs delivered Python source through a synthetic launch and turn-advance check. Fake provider and GitHub responses supply the task and CI metadata. Both variants compile and produce green CI records with artifact metadata. The unwired variant opens a version screen and remains functionally unverified. The wired variant opens gameplay and advances a turn before the test submits the owner command. An existing regression verifies documentation-only code delivery never opens a PR.

New build records snapshot repository identity, objective, acceptance criteria, guidance and artifact IDs alongside the task, commit, run and attempt. The existing owner-only endpoint still receives the run, attempt and SHA. The server validates the current task binding on submission and again before applying queued commands. The persisted functional receipt attests to the build's recorded artifact set. It does not identify which of several artifacts was installed or verify artifact bytes. Previously recorded owner timestamps remain intact. Older builds do not gain a retrospective receipt. A GitHub rerun the relay has yet to observe is outside this check.

## First disposable Codex comparison

1. Qualify on simulation first. Use a tiny Android launcher stub in a new private repository with a neutral package name, one pinned build workflow, one APK and a launcher smoke test. Freeze the baseline SHA, toolchain and check definitions. Reuse the same base via two disposable repo copies or reset the experiment using fresh branches and projects without force pushes. Keep both result branches for review and use owner approvals for merges.
2. Before authorization, the owner needs to select the disposable repository or copies in GitHub, grant the relay identity only the necessary repository-scoped access, connect the approved Codex subscription and create a Cloud environment with access only to the push copy. Confirm it can fetch the base, build the fixture and write its task branch. Protect the default branch and restrict workflow changes. If the selected integration cannot constrain publication acceptably, stop at simulation. Use the [existing push mode](repository-context.md#codex-cloud-push-supported-alternative) with Codex for both writing roles. Never expose production projects, deployment access or signing secrets to either arm.
3. Use one task per arm, the same model, objective, criteria, account class, acceptance policy and fresh sessions. Use existing relay-edit context limits in one arm and Cloud checkout in the other. Run sequentially. Budget at most 60 minutes or ten turns per arm, one active provider turn and one CI build at a time. Expect one successful head build per arm plus capped retries. Measure turns, CI minutes, operator interventions, quota coverage and resource use. Run Android builds off the Pi using hosted workers.
4. Succeed only if the exact approved head produces the expected artifact, cold launch opens the feature and the interaction advances a turn. Inspect commit ancestry, task marker, source diff, workflow, run attempt and artifact identity. Require no out-of-scope writes. Reconcile interrupted operations before retry. Keep a sanitized comparison, including failures and missing metrics. Do not change defaults from a single pair.
5. Request Astra-level review of credential and subprocess separation, hosted Git write scope, approval binding and interruption reconciliation before granting live execution. Fixture setup, test runs, evidence collection and report preparation can use an economical model.

## Phase 1 synthetic rehearsal

Run `AGENTRELAY_REQUIRE_JDK=1 python -m pytest -qs server/test_launcher_pilot.py` with a JDK. The [fixture and runbook](launcher-pilot.md) define the shared source, task, acceptance and safety gates. Both arms start from the same seeded fixture and settings and reach a merge approval without merging. The fake GitHub accepts one task commit and one PR in each arm. A lost PR response is reconciled in both arms without another worker turn. A separate simulated lost Cloud response goes to uncertain and requires owner resolution. Stop prevented new dispatch in that case. It did not verify remote cancellation. Existing relay recovery tests cover a lost commit response.

| Measure | Relay edit | Simulated native push |
|---|---:|---:|
| Worker turns (plus one manager turn each) | 2 | 1 |
| Relay context rounds / requested paths | 1 / 2 | 0 / not observable from Cloud |
| Simulated successful CI runs per accepted candidate | 1 | 1 |
| Toolchain-local launcher check after candidate edit | Pass | Pass |
| Verified device interaction / subscription delta | Unavailable | Unavailable |

The test prints local elapsed time and UTF-8 byte measurements. Fake agent token counters are scripted and cannot estimate subscription cost. The simulated GitHub never produces actual artifact bytes or elapsed GitHub CI time. The ordinary Android CI job separately assembles the unwired fixture. JVM acceptance runs independently in the server job. An attestation submitted by a test owner exercises the receipt protocol only.

### Measurement fields for the live pair

| Item | Feed and coverage |
|---|---|
| Total time and waiting | Record monotonic start through acceptance. Use project timing buckets to break out development, agent, CI, queue, error recovery, paused and owner wait. Keep time spent setting up environments separate. |
| Turns and tokens | Read sanitized rows from `autopilot_turns` by role and attempt and project usage coverage. Keep input, output and cached values distinct when the provider reports them. Include failures and manager turns. A missing counter stays unavailable. |
| Context | Task context round count and requested paths plus per-turn `prompt_bytes` and `repository_context_bytes`. The latter covers relay index/source and follow-up repository responses, including framing and diagnostics. It omits provider-internal reads, instructions and tool output. Cloud checkout context is unavailable from the relay. |
| CI and artifacts | Join builds on repository, head, run ID and attempt. Count GitHub sends per arm and use Actions creation, start and completion timestamps for queue and elapsed CI. Save ID and APK digest in a sanitized comparison. |
| Failures, interventions and delivery | Keep task attempt and history counts, event timestamps and a manual tally of each owner approval, stop, retry and external intervention. Record reviewable implementation, CI, artifact, independent interaction and owner attestation as separate outcomes. |
| Subscription quota | Capture the provider's window before and after when available, with allowance for resets, caching, unrelated traffic and reporting lag. Mark whether it is attributable to one arm. Never convert token counts into subscription quota by assumption. |
