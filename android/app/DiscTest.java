// The digest of a boot program and the console's language. java -cp CLASSES DiscTest.java SHA256 [BOOT_PROGRAM...]
// Every BOOT_PROGRAM, from your own discs, must have the digest SHA256.
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.nio.file.*;

public class DiscTest {
    static void check(boolean ok, String what) { if (!ok) throw new AssertionError(what); }
    public static void main(String[] args) throws Exception {
        Class<?> discs = Class.forName("org.pipeknight.mobile.Discs");
        Method digest = discs.getDeclaredMethod("digest", ByteBuffer.class), language = discs.getDeclaredMethod("language", String.class);
        digest.setAccessible(true);
        language.setAccessible(true);
        check(digest.invoke(null, ByteBuffer.wrap(new byte[] {1, 2, 3})).equals("039058c6f2c0cb492c533b0a4d14ef77cc0f78abccced5287d84a1a2011cfb81"), "SHA-256");
        for (int i = 1; i < args.length; i++) {
            byte[] elf = Files.readAllBytes(Paths.get(args[i]));
            check(digest.invoke(null, ByteBuffer.wrap(elf)).equals(args[0]), "another program: " + args[i]);
            elf[elf.length / 2] ^= 1;
            check(!digest.invoke(null, ByteBuffer.wrap(elf)).equals(args[0]), "one changed bit went unnoticed: " + args[i]);
        }
        Object[][] pairs = {{"en", 1}, {"fr", 2}, {"es", 3}, {"de", 4}, {"it", 5}, {"ru", 1}, {"ja", 1}, {"", 1}};
        for (Object[] p : pairs) check(language.invoke(null, p[0]).equals(p[1]), "language " + p[0]);
        System.out.println("Discs: ok, " + Math.max(0, args.length - 1) + " programs");
    }
}
