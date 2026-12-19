# Android command center handoff

- Branch `feat/21-android-command-center`, PR #26 into `feat/20-canonical-projects` (PR #24).
- Latest tested implementation at the start of this checkpoint was `a77d4bd`. Use `git log -1 --oneline` and PR #26 checks for the current tip.
- Claude owns backend integration and the final APK. Coordination is in issue #21. This branch changes `android/**` only.

## Implementation

- `AgentNetwork.kt` and `ProjectData.kt` render recorded agents, task dependencies and backend edges with selectable nodes, scroll panning, zoom controls and collapsible branches. The tree uses recorded parent IDs. Legacy relay data comes from the existing thread ledger and session references. No synthetic delegations are inferred.
- `CommandCenter.kt` adds mobile task list and compact board, agent/provider/stage filters, clearer assignments, grouped and filterable activity, concise build/commit/PR links, current CI states and usage coverage.
- `Teams.kt`, `Projects.kt` and `WorkspaceModel.kt` consume the provider, model catalog, team, project configuration and rename contracts from `docs/agents-api.md` on the canonical branch. Older relay endpoints can return 404 without breaking Projects.
- `DesignSystem.kt`, `Workspace.kt`, `MainActivity.kt` and Android theme resources align launch chrome, system icon contrast and the in-app palette. The owner-authorized transport adds PUT for team saves.

## Verification and continuation

CI compiled Android and ran the existing relay smoke job at `ac08358` (run 49425542289) and `a77d4bd` (run 49426262924). Follow the PR tip check for later changes. The local workspace had no Android emulator or paired handset. The currently deployed Pi was untouched.

1. Fetch PR #26 and the latest canonical backend branch. Integrate Android as a single frontend change. Run the PR Android job and publish the resulting canonical APK.
2. Use an isolated relay with the new APIs and a physical phone. Verify open/resume in Direct, discovery, light/dark system bars, portrait and wide layouts, readable long titles, approvals and recovery. In Projects verify network selection, both scroll axes, zoom and branch expansion, task filters, project rename after polling, and team preset/create/edit/default/override persistence.
3. Smoke-test live response shapes. Verify Claude is labeled as local CLI when the API says `local_cli`, fallback links come from recorded edges, missing quota and token fields stay unknown, and APK artifacts open through GitHub. The draft contract is the last implementation reference at this checkpoint. No live multi-provider run or rendered screenshot was verified here.
4. Build feedback includes CI run, task and commit in the existing feedback objective. Structured build-to-feedback-task lineage needs a backend field. Keep web artifacts as downloads until there is a separately authorized isolated preview origin without relay credentials. Manual assignment and model escalation controls depend on final backend support. The current UI configures role-based assignments and provider failover.
