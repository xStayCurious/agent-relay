package org.agentrelay.pilot;

import android.app.Activity;
import android.os.Bundle;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

public final class MainActivity extends Activity {
    @Override
    public void onCreate(Bundle state) {
        super.onCreate(state);
        Launcher.open(this::showBuildInfo, this::showGame);
    }

    private void showBuildInfo() {
        TextView info = new TextView(this);
        info.setText("Launcher Pilot build 1");
        setContentView(info);
    }

    private void showGame() {
        Game game = new Game();
        LinearLayout screen = new LinearLayout(this);
        screen.setOrientation(LinearLayout.VERTICAL);
        TextView turn = new TextView(this);
        turn.setText("Turn " + game.turn());
        Button move = new Button(this);
        move.setText("Play move");
        move.setOnClickListener(view -> {
            game.play();
            turn.setText("Turn " + game.turn());
        });
        screen.addView(turn);
        screen.addView(move);
        setContentView(screen);
    }
}
