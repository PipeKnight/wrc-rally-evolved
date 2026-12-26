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
    }
}
