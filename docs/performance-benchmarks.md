# What reached the user?

## Historical baseline, 2026-12-19 UTC

Read-only GitHub sample from [Pegs and Jokers](https://github.com/xStayCurious/pegs-and-jokers) through main b2f3f98. There were 21 commits on the returned default-branch history, 23 PRs (20 merged, three open) and 53 Android workflow runs (32 pull request, 21 push). Of those runs 46 passed, six failed and one was cancelled. These include unrelated work and different heads. They cannot be used as a task success rate.

| Evidence | What happened | Interpretation |
|---|---|---|
| [#3](https://github.com/xStayCurious/pegs-and-jokers/pull/3), [#7](https://github.com/xStayCurious/pegs-and-jokers/pull/7)–[#12](https://github.com/xStayCurious/pegs-and-jokers/pull/12) | An open branch already touched MainActivity. Setup, UI, session and online work landed separately. | Useful components could accumulate while the default launcher still showed build information. Inspect active branches read-only before duplicating work. |
| [#13](https://github.com/xStayCurious/pegs-and-jokers/pull/13/files) and [#14](https://github.com/xStayCurious/pegs-and-jokers/pull/14/files) | Each merged one Markdown file. Both reported missing launcher source. The second explicitly describes the truncated path list and edit restriction. [Run 50207369481](https://github.com/xStayCurious/pegs-and-jokers/actions/runs/50207369481) and [50208112911](https://github.com/xStayCurious/pegs-and-jokers/actions/runs/50208112911) passed. | Two consecutive feedback PRs, two green head checks and zero launcher fixes. Their creation-to-update run intervals total 313 seconds, including queue time. A blocked report should update the task without a delivery PR. |
| [#15](https://github.com/xStayCurious/pegs-and-jokers/pull/15/files), [#16](https://github.com/xStayCurious/pegs-and-jokers/pull/16), [#17](https://github.com/xStayCurious/pegs-and-jokers/pull/17/files) | A controller and test landed. #16 failed [manifest lint](https://github.com/xStayCurious/pegs-and-jokers/actions/runs/50430619402). #17 used the same base 31e03ba and replaced BuildInfoScreen with GameApp in MainActivity. | Differentiate a real build defect from a stale relay reference. #17 merged about 36 hours after #13 opened. That interval includes unknown idle time. |
| [#18](https://github.com/xStayCurious/pegs-and-jokers/pull/18/files)–[#23](https://github.com/xStayCurious/pegs-and-jokers/pull/23/files) | Architecture documentation, rules, startup, rendering, pass-and-play and visual work followed. | Count documentation against its own objective. The latest visual diff and CI cannot establish device playability. |

Reproduce with authenticated read-only GitHub REST calls against that repository. Page through commits at the pinned main revision, pulls with state=all, files per PR, and actions/runs. Restrict to the snapshot (PR numbers through 23 and runs through 50524626968), deduplicate by run ID and retain attempt numbers. Join head SHA to PR head, distinguish push from pull_request, inspect the actual diff. Reruns, later PR edits and expired logs can change results.

No live project database or provider statement was read. Per-task turns, repeated prompts, old approval order, token and quota use, API calls, operator time and device results remain unknown. The two reports support a context failure. They cannot establish how many retries occurred or whether native execution would have been faster.

## Controlled comparison

On approved disposable copies only, freeze the source tree at 4c1f1c9a9d44cf90b1ddcfaea2cae21248bb7ace. Give both arms the same goal, acceptance script, tool budget, model, account class and fresh session. Compare current relay edits with default context against existing Codex Cloud push with a verified checkout. Randomize order within at least five paired trials, isolate caches, report warm runs separately. Vary model or add an index only in a subsequent experiment. Stop at 60 minutes or ten turns per arm. Record capped failures.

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
