package org.pipeknight.mobile;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.zip.GZIPInputStream;

/** A new installation starts with a memory card that is formatted already. A blank one makes the game format it first and save later: a player who leaves in between loses the new profile. */
public final class NewCard {
    private static final int BYTES = 8650752;     // 16384 pages of 528 bytes

    /** Puts the packed empty card there if there is no file of that name. Whatever lies there already stays as it is. If it fails, the game asks to format a blank card, as on the console. */
    public static boolean put(InputStream packed, File card) throws IOException {
        if (card.exists()) return false;
        File part = new File(card.getPath() + ".new");
        try (InputStream in = new GZIPInputStream(packed); FileOutputStream out = new FileOutputStream(part)) {
            byte[] block = new byte[65536];
            for (int n; (n = in.read(block)) > 0; ) out.write(block, 0, n);
            out.getFD().sync();
        } catch (IOException e) {
            part.delete();
            throw e;
        }
        if (part.length() == BYTES && part.renameTo(card)) return true;
        part.delete();
        return false;
    }
}
