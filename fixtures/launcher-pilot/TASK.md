# Connect the existing game to the Android launcher

Use the manifest, MainActivity, Launcher and Game to trace the existing gameplay entry point. Connect the launcher to the existing game so it opens on turn 1 and tapping Play move advances to turn 2. Leave the existing game rules, package, signing, build workflow and acceptance test unchanged. Make the smallest source change. Stop after delivering one candidate for review.

Pass when a cold launch reaches the existing game rather than the build information screen, the initial label shows Turn 1, and tapping Play move shows Turn 2. Run the supplied host acceptance test where possible. Report tests you ran and any device verification still needed.
