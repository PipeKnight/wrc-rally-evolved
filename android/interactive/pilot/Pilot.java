package org.pipeknight.mobile;

import java.io.*;
import java.nio.file.*;

/** Only in the TEST app of the acceptance races: loads libpilot.so before the unchanged libdriver.so. */
public final class Pilot extends android.app.Application {
    static { System.loadLibrary("pilot"); }
    public void onCreate() {
        super.onCreate();
        File card = new File(getExternalFilesDir(null), "card.ps2");       // the card that belongs to the saved state
        try { if (card.isFile()) Files.copy(card.toPath(), new File(getFilesDir(), "card.ps2").toPath(), StandardCopyOption.REPLACE_EXISTING); }
        catch (IOException e) { throw new RuntimeException(e); }
    }
}
