package org.pipeknight.mobile;

import java.io.*;
import java.nio.file.*;

/** Only in the TEST app of the acceptance races: loads libpilot.so before the unchanged libdriver.so. */
public final class Pilot extends android.app.Application {
    static { System.loadLibrary("pilot"); }
    public void onCreate() {
        super.onCreate();
        File plan = new File(getExternalFilesDir(null), "pilot.txt");
        try { if (plan.isFile()) for (String line : Files.readAllLines(plan.toPath()))
            if (line.startsWith("half ")) getSharedPreferences("org.pipeknight.mobile.Driver", MODE_PRIVATE).edit().putBoolean("half", line.endsWith("true")).commit(); }
        catch (IOException e) { throw new RuntimeException(e); }
        File card = new File(getExternalFilesDir(null), "card.ps2");       // the card that belongs to the saved state
        try { if (card.isFile()) Files.copy(card.toPath(), new File(getFilesDir(), "card.ps2").toPath(), StandardCopyOption.REPLACE_EXISTING); }
        catch (IOException e) { throw new RuntimeException(e); }
        // The app's own test report lies in its private folder. Bring it to where adb can read it.
        File report = new File(getFilesDir(), "report.txt"), out = new File(getExternalFilesDir(null), "report.txt");
        Thread copies = new Thread(() -> {
            for (;; android.os.SystemClock.sleep(20000)) {
                try (OutputStream to = report.isFile() ? new FileOutputStream(out) : null) { if (to != null) Files.copy(report.toPath(), to); }   // not a copy of its access rights
                catch (IOException e) { android.util.Log.w("Pilot", e); }
            }
        });
        copies.setDaemon(true);
        copies.start();
        hands();
    }

    private volatile android.app.Activity front;

    /**
     * Fingers that adb does not have: it can only put down one. Each new text in hands.txt is played once, whatever it says first is its number:
     *   fingers MS X,Y [X,Y]   one or two fingers go down one after the other, stay for MS and go up, through the Activity as real ones do
     *   tilt MS DEGREES        what the sensor would report, without the sensor itself; needs "steering = tilt" in touch.txt
     */
    private void hands() {
        registerActivityLifecycleCallbacks(new ActivityLifecycleCallbacks() {
            public void onActivityCreated(android.app.Activity a, android.os.Bundle b) {}
            public void onActivityStarted(android.app.Activity a) {}
            public void onActivityResumed(android.app.Activity a) { front = a; }
            public void onActivityPaused(android.app.Activity a) { front = null; }
            public void onActivityStopped(android.app.Activity a) {}
            public void onActivitySaveInstanceState(android.app.Activity a, android.os.Bundle b) {}
            public void onActivityDestroyed(android.app.Activity a) {}
        });
        File script = new File(getExternalFilesDir(null), "hands.txt");
        Thread plays = new Thread(() -> {
            for (String last = "";; android.os.SystemClock.sleep(150)) {
                try {
                    String text = script.isFile() ? new String(Files.readAllBytes(script.toPath()), "UTF-8") : "";
                    if (text.equals(last) || !text.endsWith("end\n")) continue;     // not yet, or not all of it
                    last = text;
                    for (String line : text.split("\n")) play(line.trim().split(" +"));
                } catch (Exception e) { android.util.Log.w("Pilot", e); }
            }
        });
        plays.setDaemon(true);
        plays.start();
    }

    private static TouchView controls(android.view.View v) {
        if (v instanceof TouchView) return (TouchView)v;
        if (v instanceof android.view.ViewGroup) for (int i = 0; i < ((android.view.ViewGroup)v).getChildCount(); i++) {
            TouchView found = controls(((android.view.ViewGroup)v).getChildAt(i));
            if (found != null) return found;
        }
        return null;
    }

    private void play(String[] words) {
        android.app.Activity a = front;
        if (a == null || words.length < 3) return;
        long ms = Long.parseLong(words[1]);
        android.util.Log.i("Pilot", "hands: " + String.join(" ", words));
        if (words[0].equals("tilt")) {
            float roll = (float)Math.toRadians(Float.parseFloat(words[2]));
            a.runOnUiThread(() -> controls(a.getWindow().getDecorView()).listen(false));
            for (long end = android.os.SystemClock.uptimeMillis() + ms; android.os.SystemClock.uptimeMillis() < end; android.os.SystemClock.sleep(16))
                a.runOnUiThread(() -> { TouchView.tilt(roll); controls(a.getWindow().getDecorView()).refresh(); });
            a.runOnUiThread(() -> controls(a.getWindow().getDecorView()).listen(true));
        } else if (words[0].equals("fingers")) {
            int n = words.length - 2;
            android.view.MotionEvent.PointerProperties[] who = new android.view.MotionEvent.PointerProperties[n];
            android.view.MotionEvent.PointerCoords[] where = new android.view.MotionEvent.PointerCoords[n];
            for (int i = 0; i < n; i++) {
                String[] at = words[i + 2].split(",");
                who[i] = new android.view.MotionEvent.PointerProperties(); who[i].id = i; who[i].toolType = android.view.MotionEvent.TOOL_TYPE_FINGER;
                where[i] = new android.view.MotionEvent.PointerCoords(); where[i].x = Float.parseFloat(at[0]); where[i].y = Float.parseFloat(at[1]);
                where[i].pressure = where[i].size = 1;
            }
            long down = android.os.SystemClock.uptimeMillis();
            for (int i = 0; i < n; i++) { touch(a, down, i == 0 ? 0 : 5 | i << 8, i + 1, who, where); android.os.SystemClock.sleep(80); }       // DOWN, POINTER_DOWN
            android.os.SystemClock.sleep(ms);
            for (int i = n; i-- > 0;) { touch(a, down, i == 0 ? 1 : 6 | i << 8, i + 1, who, where); android.os.SystemClock.sleep(80); }           // POINTER_UP, UP
        }
    }

    private static void touch(android.app.Activity a, long down, int action, int count, android.view.MotionEvent.PointerProperties[] who, android.view.MotionEvent.PointerCoords[] where) {
        a.runOnUiThread(() -> {
            android.view.MotionEvent e = android.view.MotionEvent.obtain(down, android.os.SystemClock.uptimeMillis(), action, count, who, where, 0, 0, 1, 1, 0, 0,
                android.view.InputDevice.SOURCE_TOUCHSCREEN, 0);
            a.dispatchTouchEvent(e);
            e.recycle();
        });
    }
}
