# Resume here

## Canonical Projects integration · issues #20 and #21

Branch `feat/20-canonical-projects`, latest implementation `6db5df9` on consolidation
`5818cfe`. Use `git log -1 --oneline` for the tip including this handoff. Base is
#19 at 95c8713. #22 and #23 are superseded. Do not separately merge them or bring
back project_pilot.py. No merge without owner approval.

- Kept Claude's #23 adaptive interviews, plan, backlog, issue/PR creation, CI fixes,
  feedback and Android Projects so there is one API and one SQLite worker.
- Ported #22 safeguards into server/autopilot.py. Tasks depend on earlier task IDs.
  Check repo, workflow, parent, attempt marker, branch, PR, exact push run and
  artifact before SHA-bound squash. A lost turn or write freezes for inspection.
- server/role_ipc.py and server/codex_cli.py give Projects a separate bounded lane
  with same-session exclusion, 30 minute CLI, 32,768 characters and 128 KiB reply.
  Direct stays compatible. Projects.kt displays dependencies, acceptance, evidence,
  uncertainty and code delivery. Default relay edits use pinned source snippets and
  exact replacements, avoiding manual Cloud environments. Optional push consumes a
  structured commit report and requires an already authorized environment.
- server/test_autopilot.py exercises the default lifecycle, CI repair and limits.
  Local targeted Projects + Direct tests passed (15). No live autonomous run.

### Ownership (December 14, 2026)

Claude holds integration ownership by owner direction. Codex is out of quota.
Step 1 is done on `55cfa4d`:
- Uncertain projects can now be resolved by the owner (Retry, Skip task or Stop).
- Unusable relay-edit replies retry instead of freezing the project.
- Repository creation and merge retries are idempotent.
- Unknown manager dependencies are dropped instead of halting the loop.
- Negative provenance is tested.

Step 2 is done: deploy/projects-autopilot.md has been rewritten. Steps 3 and 4 follow.

Later on the same branch (Claude): `add72ba` adds per-role model policies, usage accounting, budgets, escalation
and context limits. `0ffdf48` adds the Android command-center redesign (tabs, agent tree, task board, timeline,
resources). The live pilot runs on the earlier deployment; nothing on the Pi was changed.

### Next actions in order

1. Finish approval/restart edge checks, validate long turns and negative provenance.
2. Replace the stale setup in deploy/projects-autopilot.md with the Pi upgrade,
   UID 10001 secret access, role update, scoped GitHub options and first pilot.
3. Open one PR against feat/android-discovery, confirm Android and server CI,
   link the one matching APK and notify #21. Preserve Direct and Tailscale.
4. Owner runs a private disposable project. Direct push capability is unverified,
   no documented headless environment creation. Existing projects need main
   and .github/workflows/build.yml with matching push artifacts. No migration
   from #22's experimental tables. Ambiguous operations require manual inspection.

Resume in the existing checkout after checking for local changes.

```bash
git status -sb
git fetch origin feat/20-canonical-projects
git switch feat/20-canonical-projects
git pull --ff-only origin feat/20-canonical-projects
git log -3 --oneline
gh issue view 21 --comments
.venv/bin/python -m pytest -q server/test_autopilot.py server/test_direct.py
gh run list --branch feat/20-canonical-projects --limit 3
```

Earlier handoffs below are historical.

## Owner-confirmed live Codex Direct

On December 14, 2026, the owner confirmed live Codex Cloud creation and
continuation from the Android app through the Pi relay. After closing and
reopening AgentRelay, the owner switched between two existing conversations.
Each returned its own historical context and retained its original UUID.
The next physical check is the Claude Cloud account and follow-up flow.

The Phase 1 relay merged at `6c7a27a`. The reviewed Phase 2A stack contains
the shared contract and approved-text validation in [#3](https://github.com/xStayCurious/agent-relay/pull/3),
the Claude adapter in [#6](https://github.com/xStayCurious/agent-relay/pull/6),
and the packaged simulation, relay role wiring, and Android updates in
[#5](https://github.com/xStayCurious/agent-relay/pull/5). The integration branch
contains Claude's exact commits for combined CI. Claude retains the
three paths in [issue #2](https://github.com/xStayCurious/agent-relay/issues/2).

The v1 compatibility test now passes with Claude's branch. The independent
#6 review found two separate fail-closed edge cases. See the [review and merge
sequence](deploy/phase-2a-review.md). Keep provider execution disabled.

## Owner deployment evidence

The owner verified merged Phase 1 on Raspberry Pi 5, Ubuntu 24.04 ARM64.
Docker Compose built and started the relay, Tailscale Serve supplied private
HTTPS, and the earlier Phase 2A Android APK authenticated and observed a
Phase 1 mock task reach queued, running and completed. Orchestration routes
require the Phase 2A server. Follow the [Pi simulation upgrade and rollback](deploy/raspberry-pi.md)
to preserve the existing volume and Serve listener. The owner has verified
Phase 2A simulation on the Pi. Live provider authorization is still pending.

## Owner-confirmed Phase 2A physical deployment

The owner deployed exact commit
`a9f6405594175b95ce2b5757f7e606d759511437` to Raspberry Pi 5 using the simulation
Compose overlay. The container built and became healthy. An Android phone
over private Tailscale HTTPS submitted an orchestration request, approved the
plan with the separate owner key, and displayed **Verified simulated evidence**.
This verifies the physical simulation deployment and phone-to-relay workflow.
Installed provider role isolation, real authentication, and live results still
require their dedicated checks.

Next is the [one-task Codex Cloud pilot](deploy/codex-first-pilot.md).
Use the provider-free Pi preparation script while leaving the working
simulation running. PR #6's two adapter findings remain open on its reviewed
head; the Codex-only pilot keeps that dispatcher disabled. Phase 3's isolated
proposal is independent of this pilot. See issue #7 for the versioned contract
handoff.
