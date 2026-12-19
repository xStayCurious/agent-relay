package org.agentrelay.pilot;

final class Game {
    private int turn = 1;

    int turn() {
        return turn;
    }

    void play() {
        turn++;
    }
}
