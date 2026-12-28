package org.pipeknight.mobile;

import java.nio.ByteBuffer;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

/** What the start of a disc needs from Java. */
final class Discs {
    /** SHA-256 as 64 small hexadecimal digits. */
    static String digest(ByteBuffer program) throws NoSuchAlgorithmException {
        MessageDigest hash = MessageDigest.getInstance("SHA-256");
        hash.update(program);
        StringBuilder text = new StringBuilder();
        for (byte b : hash.digest()) text.append(String.format("%02x", b & 255));
        return text.toString();
    }
    /** The console's number for the phone's language, or English where the games have no text in it. */
    static int language(String code) {
        switch (code) {
            case "fr": return 2;
            case "es": return 3;
            case "de": return 4;
            case "it": return 5;
            default: return 1;
        }
    }
}
