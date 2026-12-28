import java.io.*;
import java.nio.file.*;
import java.util.Arrays;
import java.util.zip.GZIPInputStream;
import org.pipeknight.mobile.NewCard;

/** Run by package.sh with the packed card of the package. A new installation gets the card; a card that is there is never changed. */
public class NewCardTest {
    static void check(boolean good, String what) { if (!good) throw new AssertionError(what); }
    public static void main(String[] args) throws IOException {
        byte[] packed = Files.readAllBytes(Paths.get(args[0])), empty = new GZIPInputStream(new ByteArrayInputStream(packed)).readAllBytes();
        check(empty.length == 8650752 && new String(empty, 0, 27, "US-ASCII").equals("Sony PS2 Memory Card Format"), "the packed file is no card");
        Path dir = Files.createTempDirectory("card"); File card = dir.resolve("card.ps2").toFile(), part = dir.resolve("card.ps2.new").toFile();
        check(NewCard.put(new ByteArrayInputStream(packed), card) && Arrays.equals(Files.readAllBytes(card.toPath()), empty) && !part.exists(), "new card");
        byte[] saved = empty.clone(); saved[5000000] ^= 1;          // a card with a save, a blank one, a damaged one, an empty file
        for (byte[] there : new byte[][] {saved, new byte[8650752], new byte[100], new byte[0]}) {
            Files.write(card.toPath(), there); card.setLastModified(1000000000000L);
            check(!NewCard.put(new ByteArrayInputStream(packed), card) && Arrays.equals(Files.readAllBytes(card.toPath()), there) && card.lastModified() == 1000000000000L && !part.exists(), "a card was changed");
        }
        card.delete(); Files.write(part.toPath(), new byte[300]);    // left over from a start that Android ended
        check(NewCard.put(new ByteArrayInputStream(packed), card) && Arrays.equals(Files.readAllBytes(card.toPath()), empty) && !part.exists(), "leftover");
        card.delete(); boolean told = false;
        try { NewCard.put(new ByteArrayInputStream(Arrays.copyOf(packed, packed.length / 2)), card); } catch (IOException e) { told = true; }
        check(told && !card.exists() && !part.exists(), "half a card");
        Files.delete(dir); System.out.println("New card: put in place once, an existing card untouched");
    }
}
