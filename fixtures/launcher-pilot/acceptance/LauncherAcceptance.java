package org.agentrelay.pilot;

public final class LauncherAcceptance {
    public static void main(String[] args) {
        int[] visits = {0};
        Launcher.open(() -> {
            throw new AssertionError("Launcher opened build information instead of the game");
        }, () -> {
            visits[0]++;
            Game game = new Game();
            if (game.turn() != 1) {
                throw new AssertionError("Game must open at turn 1");
            }
            game.play();
            if (game.turn() != 2) {
                throw new AssertionError("A move must advance the turn");
            }
        });
        if (visits[0] != 1) {
            throw new AssertionError("Launcher must open exactly one game");
        }
    }
}
