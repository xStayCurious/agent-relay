# Launcher pilot fixture

Use Java 17, Gradle 8.9, Android SDK platform 35 and Build Tools 35.0.0. The application has no runtime network or service dependencies. The first Gradle build fetches standard build dependencies. The APK uses the local debug key.

Run `gradle :app:assembleDebug --no-daemon --max-workers=2` to build. The push workflow uploads `app-debug` for task branches. The baseline intentionally compiles with the wrong screen wired.

Run `bash acceptance/check.sh` for the independent JVM check. It must fail at baseline with the launcher assertion and pass after wiring. The JVM check tests the same routing helper and game state used by the Activity. Confirm the actual button and label on an emulator or disposable device with the exact debug APK.
