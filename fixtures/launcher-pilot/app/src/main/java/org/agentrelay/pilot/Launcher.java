package org.agentrelay.pilot;

final class Launcher {
    private Launcher() {}

    static void open(Runnable showBuildInfo, Runnable showGame) {
        showBuildInfo.run();
    }
}
