# Android signing and releases

AgentRelay release APKs are signed with one permanent key, so each new release installs over the previous one.
Installing over the previous release keeps the connection settings, Android Keystore credentials, conversations and
preferences. Android refuses an update that is signed by a different key or that has a version code that is not
higher.

| Build | Application ID | Label | Signed by | Where |
| --- | --- | --- | --- | --- |
| Release | `org.agentrelay` | AgentRelay | your permanent key | GitHub Releases, tags `android-b<versionCode>` |
| Development | `org.agentrelay.dev` | AgentRelay Dev | a throwaway CI debug key | `AgentRelay-debug` artifact of each Check run |

The two apps install side by side and never share data. Use the release app day to day.

## How it is protected

- **Gradle never sees the key.** Gradle builds an unsigned APK. `android/release/sign.sh` signs it in a separate job
  that has no build plugins or dependencies.
- **The key lives in one guarded environment.** It is stored only as secrets of the `android-release` GitHub
  environment. That environment requires your approval for each run and is limited to the branches you list. Pull
  requests, forks and agent branches (`agent/**`) cannot read it. No relay or agent environment holds it.
- **The pin is checked twice.** The `ANDROID_CERT_SHA256` repository variable holds the certificate fingerprint,
  which is public. The signing job and the publishing job each refuse an APK signed by any other certificate.
- **Each release is checked against the previous one.** The publishing job compares it with the previous release's
  APK: the same application ID, the same certificate and a higher version code. It also refuses a debuggable APK.
- **Version codes always increase.** Each release gets the last `android-b*` tag plus one, starting at 100. Version
  codes are never reused. The workflow's concurrency group means only one release runs at a time.
- **Checked on every push.** The Check workflow runs the same scripts with a throwaway key: two builds must be
  compatible, and a foreign key, a downgrade or a pin mismatch must be refused.

## One-time setup (owner, about 10 minutes)

Do this on your own computer, which needs a JDK for `keytool`. Do not do it on the Pi or in an agent session.

**1. Create the key.** Choose a long password when keytool asks. PKCS12 uses that same password for the key.

```bash
keytool -genkeypair -v -keystore agentrelay-release.p12 -storetype PKCS12 \
  -alias agentrelay -keyalg RSA -keysize 4096 -validity 36500 -dname "CN=AgentRelay"
keytool -list -v -keystore agentrelay-release.p12 -alias agentrelay | grep 'SHA256:'
```

The second command prints the certificate fingerprint, for example `SHA256: AB:CD:…`. You will pin it in step 4.

**2. Back it up before anything else.** If the key is lost, no future APK can update the installed app. You would
have to uninstall the app and lose its data.
- Keep two copies of `agentrelay-release.p12` offline, for example an encrypted USB drive and an encrypted backup.
- Keep the password, alias and fingerprint in your password manager, not next to the file.

**3. Create the environment.** In GitHub, go to agent-relay, then Settings → Environments → New environment, and
name it `android-release`.
- **Required reviewers:** yourself.
- **Deployment branches and tags:** Selected branches. Add `main` and, until PR #24 is merged,
  `feat/20-canonical-projects`.
- **Environment secrets:**
  - `ANDROID_KEYSTORE_BASE64`: the output of `base64 -w0 agentrelay-release.p12`. On macOS, use `base64 -i
    agentrelay-release.p12`.
  - `ANDROID_KEYSTORE_PASSWORD`
  - `ANDROID_KEY_ALIAS`: `agentrelay`
  - `ANDROID_KEY_PASSWORD`: the same password.

**4. Pin the certificate.** Go to Settings → Secrets and variables → Actions → Variables → New repository variable.
Name it `ANDROID_CERT_SHA256` and paste the fingerprint from step 1. Colons and letter case are ignored.

With the GitHub CLI, steps 3 and 4 are as follows (create the environment and its rules in the web UI first):

```bash
R=xStayCurious/agent-relay
base64 -w0 agentrelay-release.p12 | gh secret set ANDROID_KEYSTORE_BASE64 --env android-release -R $R
gh secret set ANDROID_KEYSTORE_PASSWORD --env android-release -R $R   # prompts
gh secret set ANDROID_KEY_PASSWORD --env android-release -R $R        # prompts
gh secret set ANDROID_KEY_ALIAS --env android-release -R $R --body agentrelay
gh variable set ANDROID_CERT_SHA256 -R $R --body 'AB:CD:…'
```

Then delete any extra local copies of the base64 text.

## Making a release

1. Change `android/release/VERSION` (for example to `0.9.1`) in a commit on an allowed branch and push it. Once the workflow is on `main`, you can also use Actions → **Android release** → Run workflow.
2. The run waits at **sign**. Approve it only if you started it and the commit is the one you expect.
3. The release `android-b<code>` appears with these files:
   - the APK;
   - `release.json`, with the application ID, version, certificate and APK SHA-256, commit, run and the continuity
     result;
   - `SHA256SUMS`.

## Installing and updating

- Download the APK from the release on the phone and open it.
- The first time, Android asks you to allow installs from that browser or file manager.
- Before the first install, check that the certificate in the release notes matches your pin.
- Later releases install over the app in place. No uninstall is needed and your data stays.

To check an APK yourself with the Android build tools:

```bash
apksigner verify --print-certs AgentRelay-*.apk | grep 'SHA-256'
sha256sum -c SHA256SUMS
```

## Signing locally instead of in CI

You can keep the key off GitHub entirely.
1. Build the unsigned APK with `gradle -p android :app:assembleRelease -Pagentrelay.versionCode=<next>
   -Pagentrelay.versionName=<x.y.z>`.
2. Sign and verify it:

```bash
export ANDROID_KEYSTORE=agentrelay-release.p12 ANDROID_KEY_ALIAS=agentrelay EXPECTED_CERT_SHA256='AB:CD:…'
read -rsp 'Keystore password: ' ANDROID_KEYSTORE_PASSWORD; export ANDROID_KEYSTORE_PASSWORD
android/release/sign.sh android/app/build/outputs/apk/release/app-release-unsigned.apk AgentRelay.apk
android/release/compare.sh previous.apk AgentRelay.apk
```

3. Attach the APK, the printed JSON and `SHA256SUMS` to a release tagged `android-b<next>`.

## Self-hosted forks

Use your own key and pin, following the same steps in your fork. To install next to the official app, also choose
your own application ID: add `-Pagentrelay.applicationId=com.example.agentrelay` to the build and set
`EXPECTED_PACKAGE` for the scripts. An APK signed by one identity never updates an app installed from another.

## Recovery

- **Lost key, backups intact:** restore the file and secrets. Nothing else changes.
- **Lost key, no backup:**
  1. Create a new key and update the secrets and the pin.
  2. Uninstall the app and install the new release. Local data is lost; the relay's projects are kept on the Pi.
- **Leaked key:** rotate it straight away.
  1. Remove the secrets.
  2. Create a new key.
  3. Use `apksigner rotate` to build a signing lineage from the old key to the new one, and sign the next release
     with `--lineage`. APK Signature Scheme v3, which `sign.sh` already enables, lets installed apps accept the new
     key.
  4. Update the pin.

  Ask for help with this step. It needs the old key one last time.
