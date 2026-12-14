# Projects autopilot

The autopilot runs inside the Direct relay. It turns an idea into a planned GitHub repository and drives
Codex Cloud tasks until the backlog, the iteration limit or the time limit ends.

## One-time owner setup

1. **GitHub token.** Create a fine-grained personal access token at
   github.com/settings/personal-access-tokens:
   - Resource owner: your account or organization.
   - Repository access: *All repositories*, so it also covers new repositories.
   - Repository permissions: Administration (read and write, for creating repositories), Contents (read and write),
     Pull requests (read and write), Issues (read and write), Workflows (read and write), Actions (read). Metadata (read) is added automatically.

   Save it on the Pi as a file only root can read, for example `/etc/agentrelay/projects-github-token`
   with mode `0600`.
2. **Relay.** Rebuild with the extra overlay:

   ```bash
   AGENTRELAY_PROJECTS_GITHUB_TOKEN_FILE=/etc/agentrelay/projects-github-token \
     docker compose -f compose.yaml -f compose.direct.yaml -f compose.projects.yaml up -d --build
   ```

   Add `-f compose.direct.claude.yaml` if you use Claude, as before. Without a token, projects can still
   plan, but repository creation stops with a clear message.
3. **Per project:** after the repository exists, create a Codex Cloud environment for it at
   chatgpt.com/codex/settings/environments, then paste its link into the project in the app. No
   supported headless API exists for this step.

## Behaviour and limits

- The manager and the workers are Codex Cloud threads on your signed-in Codex role, one turn at a time.
  A chat message sent while an agent turn is running is rejected as "role busy". Retry it afterwards.
- Workers return complete file contents as JSON. The relay commits them to `agent/<task>`, opens a PR,
  waits for CI, and asks Codex to fix failures (up to 3 attempts). It merges according to your autonomy setting.
- Repository creation always needs your approval. The relay never deletes repositories, force-pushes,
  releases or deploys.
- Pause and Stop take effect after the current step. A running Codex Cloud turn cannot be cancelled.
