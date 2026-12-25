import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;
import javax.imageio.ImageIO;

/** Writes TEST across a game's icon, for the apps that only measure: java TestIcon.java IN.png OUT.png */
final class TestIcon {
    public static void main(String[] args) throws Exception {
        BufferedImage in = ImageIO.read(new File(args[0]));
        int w = in.getWidth(), h = in.getHeight(), band = h * 2 / 5;
        BufferedImage out = new BufferedImage(w, h, BufferedImage.TYPE_INT_ARGB);
        Graphics2D g = out.createGraphics();
        g.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
        g.drawImage(in, 0, 0, null);
        g.setColor(new Color(0xffd000));
        g.fillRect(0, (h - band) / 2, w, band);
        g.setColor(Color.BLACK);
        g.setFont(new Font(Font.SANS_SERIF, Font.BOLD, band * 4 / 5));
        FontMetrics m = g.getFontMetrics();
        double fit = Math.min(1, w * .9 / m.stringWidth("TEST"));
        g.translate(w / 2.0, h / 2.0);
        g.scale(fit, fit);
        g.drawString("TEST", -m.stringWidth("TEST") / 2, (m.getAscent() - m.getDescent()) / 2);
        g.dispose();
        ImageIO.write(out, "png", new File(args[1]));
    }
}
