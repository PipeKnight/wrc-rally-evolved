package org.pipeknight.mobile;

import android.content.Context;
import android.graphics.*;
import android.hardware.*;
import android.view.*;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Collections;

/** On-screen controls. The gestures are GT3 Revisited's (native, see touch/README.md); this view passes the
 *  fingers on and draws what comes back, after the drawing code of its src/app/screen_touch_overlay.cpp (MIT). */
final class TouchView extends View implements SensorEventListener {
    static final int DOWN = 0, MOVE = 1, UP = 2, CANCEL = 3, OTHER_INPUT = 4;
    static native void configure(String ini);
    static native void area(float width, float height, float left, float top, float right, float bottom);
    static native void event(int action, int id, float x, float y, float pressure);
    static native void tilt(float radians);
    static native String widgets(float[] out);

    private static final int ROW = 13, BODY = 0x0e1016, RIM = 0xe1e6f0, INK = 0xf0f2f6, HOT = 0xffc428, HELD = 0x6e5614;
    private static final int GAS = 0x5ad278, BRAKE = 0xf05a50;
    private static final int BUTTON = 0, DPAD = 1, PEDAL = 2, STEERING = 3, STICK = 5;
    private final float[] rows = new float[ROW * 32];
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF box = new RectF();
    private final Path path = new Path();
    // The glass look is our own drawing: one light from above, so every pane shares two gradients of height 1.
    private static final LinearGradient SHEEN = new LinearGradient(0, 0, 0, 1,
            new int[] {0x6cffffff, 0x24ffffff, 0x10ffffff, 0x2cffffff}, new float[] {0, .45f, .7f, 1}, Shader.TileMode.CLAMP);
    private static final LinearGradient EDGE = new LinearGradient(0, 0, 0, 1,
            new int[] {0xffffffff, 0x70ffffff, 0xb0ffffff}, new float[] {0, .6f, 1}, Shader.TileMode.CLAMP);
    private final Matrix fit = new Matrix();
    private final Path pane = new Path();
    /** The player's other look: panes of glass with icons, all drawn here. Places and sizes are the same in both looks. */
    boolean icons;
    /** The game's places that keep its instruments free, see clear_places in host.hpp. */
    boolean clear = true;
    private boolean tilting;
    private float roll;
    private int fingers;

    TouchView(Context context) { super(context); }

    /** steering: stick, tilt or buttons. */
    void begin(String steering) {
        // touch.txt in the app's own folder: lines such as "drive.gas = right 45 bottom 70 size 1.2" or "brake = left", see gt3/input/touch_controls.h.
        // They come first, and the first line about something counts.
        String own = "";
        try {
            own = new String(Files.readAllBytes(new File(getContext().getExternalFilesDir(null), "touch.txt").toPath()), StandardCharsets.UTF_8);
        } catch (IOException | RuntimeException none) {}
        java.util.regex.Matcher line = java.util.regex.Pattern.compile("(?m)^\\s*steering\\s*=\\s*(\\w+)").matcher(own);
        if (line.find()) steering = line.group(1);
        configure("[touch]\n" + own + "\nsteering = " + steering + (clear ? "\nclear = on\n" : "\n"));
        tilting = steering.equals("tilt");
        setVisibility(VISIBLE);
    }
    /** The sensor runs only while the game does. */
    void listen(boolean on) {
        SensorManager sensors = getContext().getSystemService(SensorManager.class);
        sensors.unregisterListener(this);
        if (on && tilting) sensors.registerListener(this, sensors.getDefaultSensor(Sensor.TYPE_ACCELEROMETER), SensorManager.SENSOR_DELAY_GAME);
    }
    public void onAccuracyChanged(Sensor sensor, int accuracy) {}
    public void onSensorChanged(SensorEvent e) {
        float side = e.values[1], up = (float)Math.hypot(e.values[0], e.values[2]);
        if (getDisplay() != null && getDisplay().getRotation() == Surface.ROTATION_270) side = -side;
        roll += .3f * ((float)Math.atan2(side, up) - roll);     // gravity, less the shaking of the hands
        tilt(roll);
    }
    /** Also after a pad was used, which hides the controls. */
    void refresh() {
        postInvalidateOnAnimation();
        postInvalidateDelayed(60);      // the guest reads the controls once per field; show what it read
    }
    void release() { event(CANCEL, 0, 0, 0, 0); refresh(); }

    protected void onSizeChanged(int w, int h, int oldW, int oldH) {
        release();
        WindowInsets insets = getRootWindowInsets();
        DisplayCutout hole = insets == null ? null : insets.getDisplayCutout();
        if (hole == null) area(w, h, 0, 0, 0, 0);
        else area(w, h, hole.getSafeInsetLeft(), hole.getSafeInsetTop(), hole.getSafeInsetRight(), hole.getSafeInsetBottom());
        // A thumb that steers from the edge must not go back.
        if (android.os.Build.VERSION.SDK_INT >= 29) setSystemGestureExclusionRects(Collections.singletonList(new Rect(0, 0, w, h)));
    }
    public boolean onTouchEvent(MotionEvent e) {
        int action = e.getActionMasked(), which = e.getActionIndex();
        if (action == MotionEvent.ACTION_CANCEL) { fingers = 0; release(); return true; }
        fingers = e.getPointerCount() - (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_POINTER_UP ? 1 : 0);
        for (int i = 0; i < e.getPointerCount(); i++) {
            if (action != MotionEvent.ACTION_MOVE && i != which) continue;
            int kind = action == MotionEvent.ACTION_MOVE ? MOVE
                     : action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_POINTER_UP ? UP : DOWN;
            event(kind, e.getPointerId(i), e.getX(i), e.getY(i), e.getPressure(i));
        }
        refresh();
        return true;
    }

    private Paint fill(int rgb, float alpha) {
        paint.setStyle(Paint.Style.FILL);
        paint.setShader(null);
        paint.setColor(rgb | Math.round(255 * Math.max(0, Math.min(1, alpha))) << 24);
        return paint;
    }
    private Paint line(int rgb, float alpha, float width) {
        fill(rgb, alpha).setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(width);
        paint.setStrokeJoin(Paint.Join.ROUND);
        paint.setStrokeCap(Paint.Cap.ROUND);
        return paint;
    }
    /** A pane in the shape of `pane`, lit from above. `tint` colours the glass by `strength`, `level` fills it from below. */
    private void glass(Canvas c, float top, float bottom, float alpha, int tint, float strength, float level, float unit) {
        fit.setScale(1, bottom - top);
        fit.postTranslate(0, top);
        SHEEN.setLocalMatrix(fit);
        EDGE.setLocalMatrix(fit);
        float clear = Math.min(1, alpha * 1.6f);
        c.drawPath(pane, line(0x000000, alpha * .35f, 3.4f * unit));        // keeps the edge visible on snow and sky
        c.drawPath(pane, fill(0x0c1420, alpha * .3f));
        if (strength > 0) c.drawPath(pane, fill(tint, strength));
        if (level > 0) {
            c.save();
            c.clipRect(-1e4f, bottom - (bottom - top) * level, 1e5f, bottom);
            c.drawPath(pane, fill(tint, .62f));
            c.restore();
            if (level < .98f) {
                c.save();
                c.clipPath(pane);
                float at = bottom - (bottom - top) * level;
                c.drawRect(-1e4f, at - .6f * unit, 1e5f, at + .6f * unit, fill(0xffffff, .9f));
                c.restore();
            }
        }
        fill(0xffffff, clear).setShader(SHEEN);
        c.drawPath(pane, paint);
        line(strength > 0 ? blend(tint) : 0xffffff, clear, 1.3f * unit).setShader(strength > 0 ? null : EDGE);
        c.drawPath(pane, paint);
        paint.setShader(null);
    }
    /** Letters on clear glass need a shadow on a bright picture. */
    private void shade(float unit) { paint.setShadowLayer(2.2f * unit, 0, .6f * unit, 0xa0000000); }
    /** Halfway to white: a coloured pane keeps a light edge. */
    private static int blend(int rgb) { return (rgb >> 1 & 0x7f7f7f) + 0x7f7f7f; }
    private void pane(RectF r, float corner) {
        pane.rewind();
        pane.addRoundRect(r, corner, corner, Path.Direction.CW);
    }
    private void text(Canvas c, String s, float x, float y, float size, int rgb, float alpha) {
        fill(rgb, alpha).setTextSize(size);
        paint.setTextAlign(Paint.Align.CENTER);
        paint.setTypeface(Typeface.DEFAULT_BOLD);
        c.drawText(s, x, y - (paint.ascent() + paint.descent()) / 2, paint);
    }
    private void triangle(Canvas c, float x, float y, float dx, float dy, float k, Paint p) {
        path.rewind();
        path.moveTo(x + dx * k, y + dy * k);
        path.lineTo(x - dx * k * .7f - dy * k, y - dy * k * .7f - dx * k);
        path.lineTo(x - dx * k * .7f + dy * k, y - dy * k * .7f + dx * k);
        path.close();
        c.drawPath(path, p);
    }
    private void symbol(Canvas c, int button, float x, float y, float s, float alpha) {
        float t = Math.max(3, s * .24f), k = s * .8f;
        switch (button) {
            case 14:
                line(0x7cb2f0, alpha, t);
                c.drawLine(x - k, y - k, x + k, y + k, paint);
                c.drawLine(x - k, y + k, x + k, y - k, paint);
                break;
            case 13: c.drawCircle(x, y, s, line(0xfa6868, alpha, t)); break;
            case 15: c.drawRect(x - k, y - k, x + k, y + k, line(0xec8cd6, alpha, t)); break;
            case 12: triangle(c, x, y + s * .1f, 0, -1, s, line(0x50d6ac, alpha, t)); break;
        }
    }
    /** A plate with sides that lean by `lean` (above 0: wider at the top), and `bars` lines across it. */
    private void plate(Canvas c, float x, float top, float bottom, float half, float lean, int bars, float t, float alpha) {
        float r = t * 1.3f;
        path.rewind();
        path.moveTo(x - half - lean + r, top);
        path.lineTo(x + half + lean - r, top);
        path.quadTo(x + half + lean, top, x + half + lean, top + r);
        path.lineTo(x + half - lean, bottom - r);
        path.quadTo(x + half - lean, bottom, x + half - lean - r, bottom);
        path.lineTo(x - half + lean + r, bottom);
        path.quadTo(x - half + lean, bottom, x - half + lean, bottom - r);
        path.lineTo(x - half - lean, top + r);
        path.quadTo(x - half - lean, top, x - half - lean + r, top);
        path.close();
        c.drawPath(path, line(INK, alpha, t));
        for (int i = 1; i <= bars; i++) {
            float y = top + (bottom - top) * i / (bars + 1), reach = (half - Math.abs(lean)) * .62f;
            c.drawLine(x - reach, y, x + reach, y, paint);
        }
    }
    /** The icon for a label; s is half its size. False if there is none. Drawn for these games, no icon files. */
    private boolean icon(Canvas c, String what, float x, float y, float s, float alpha) {
        float t = s * .17f;
        switch (what) {
            case "GAS": plate(c, x, y - 1.7f * s, y + 1.7f * s, .72f * s, -.17f * s, 5, t, alpha); return true;
            case "BRAKE":
                plate(c, x, y - 1.4f * s, y + .5f * s, .9f * s, .1f * s, 3, t, alpha);
                c.drawLine(x, y + .6f * s, x, y + 1.6f * s, line(INK, alpha, t * 2));
                return true;
            case "||":
                line(INK, alpha, s * .3f);
                c.drawLine(x - .3f * s, y - .5f * s, x - .3f * s, y + .5f * s, paint);
                c.drawLine(x + .3f * s, y - .5f * s, x + .3f * s, y + .5f * s, paint);
                return true;
            case "HB":
                line(INK, alpha, t);
                c.drawCircle(x, y, .72f * s, paint);
                for (int side = 0; side < 2; side++) c.drawArc(x - 1.1f * s, y - 1.1f * s, x + 1.1f * s, y + 1.1f * s, 180 * side - 42, 84, false, paint);
                path.rewind();
                path.moveTo(x - .2f * s, y + .38f * s);
                path.lineTo(x - .2f * s, y - .36f * s);
                path.lineTo(x + .04f * s, y - .36f * s);
                path.arcTo(x - .18f * s, y - .36f * s, x + .26f * s, y + .08f * s, -90, 180, false);
                path.lineTo(x - .2f * s, y + .08f * s);
                c.drawPath(path, paint);
                return true;
            case "CAM":
                path.rewind();
                path.setFillType(Path.FillType.EVEN_ODD);
                path.addRoundRect(x - s, y - .55f * s, x + s, y + .75f * s, .18f * s, .18f * s, Path.Direction.CW);
                path.addCircle(x, y + .1f * s, .4f * s, Path.Direction.CW);
                path.addCircle(x, y + .1f * s, .2f * s, Path.Direction.CW);
                c.drawPath(path, fill(INK, alpha));
                path.setFillType(Path.FillType.WINDING);
                c.drawRoundRect(x - .42f * s, y - .8f * s, x + .42f * s, y - .45f * s, .12f * s, .12f * s, paint);
                return true;
            case "REAR":
                // A mirror on its stalk, with the road behind.
                plate(c, x, y - .5f * s, y + .55f * s, .95f * s, .1f * s, 0, t, alpha);
                c.drawLine(x, y - .5f * s, x, y - .95f * s, paint);
                c.drawLine(x, y - .2f * s, x, y + .25f * s, paint);
                c.drawLine(x - .22f * s, y + .04f * s, x, y + .25f * s, paint);
                c.drawLine(x + .22f * s, y + .04f * s, x, y + .25f * s, paint);
                return true;
        }
        return false;
    }
    protected void onDraw(Canvas canvas) {
        String[] labels = widgets(rows).split("\n", -1);
        float unit = getHeight() / 360f;
        paint.clearShadowLayer();
        boolean any = false;
        for (int i = 0; i + 1 < labels.length; i++) {
            int at = i * ROW, kind = (int)rows[at], button = (int)rows[at + 6];
            boolean round = rows[at + 1] == 1, held = rows[at + 7] != 0;
            float x = rows[at + 2], y = rows[at + 3], w = rows[at + 4], h = rows[at + 5], value = rows[at + 8];
            float alpha = rows[at + 12], ink = Math.min(1, alpha * (icons ? 2 : 1.7f));
            int color = held ? HOT : INK;
            any |= held;
            if (kind == STEERING) {
                // Only the thumb's place: the area itself is empty screen.
                if (!held) continue;
                float ox = rows[at + 9], oy = rows[at + 10], knob = rows[at + 11], range = .14f * 640 * unit;
                box.set(ox - range, oy - 6 * unit, ox + range, oy + 6 * unit);
                if (icons) {
                    pane(box, 6 * unit);
                    glass(canvas, box.top, box.bottom, alpha, 0, 0, 0, unit);
                    pane.rewind();
                    pane.addCircle(knob, oy, 15 * unit, Path.Direction.CW);
                    glass(canvas, oy - 15 * unit, oy + 15 * unit, alpha, HOT, .45f, 0, unit);
                    continue;
                }
                canvas.drawRoundRect(box, 6 * unit, 6 * unit, fill(BODY, alpha * .55f));
                canvas.drawRoundRect(box, 6 * unit, 6 * unit, line(RIM, alpha * .7f, 1.2f * unit));
                canvas.drawCircle(knob, oy, 15 * unit, fill(HELD, alpha * .8f));
                canvas.drawCircle(knob, oy, 15 * unit, line(HOT, alpha, 1.2f * unit));
                continue;
            }
            if (kind == STICK) {
                // The plate stays, the knob goes with the thumb. The two marks show full lock.
                float knobX = rows[at + 11], knobY = rows[at + 10], k = w * .36f;
                pane.rewind();
                pane.addCircle(x, y, w, Path.Direction.CW);
                if (icons) glass(canvas, y - w, y + w, alpha * .7f, 0, 0, 0, unit);
                else {
                    canvas.drawPath(pane, fill(BODY, alpha * .4f));
                    canvas.drawPath(pane, line(RIM, alpha * .7f, 1.2f * unit));
                }
                line(INK, ink * .7f, 1.6f * unit);
                for (int side = -1; side <= 1; side += 2) canvas.drawLine(x + side * w * .84f, y, x + side * w * .95f, y, paint);
                pane.rewind();
                pane.addCircle(knobX, knobY, k, Path.Direction.CW);
                if (icons) glass(canvas, knobY - k, knobY + k, alpha, HOT, held ? .45f : 0, 0, unit);
                else {
                    canvas.drawPath(pane, fill(held ? HELD : BODY, alpha * .8f));
                    canvas.drawPath(pane, line(held ? HOT : RIM, alpha, 1.2f * unit));
                }
                canvas.drawCircle(knobX, knobY, k * .36f, fill(INK, ink));
                continue;
            }
            if (round) box.set(x - w, y - w, x + w, y + w); else box.set(x, y, x + w, y + h);
            float cx = box.centerX(), cy = box.centerY(), corner = round ? w : Math.min(10 * unit, Math.min(w, h) / 2);
            if (kind == DPAD) {
                float arm = w / 3;
                path.rewind();
                path.addRoundRect(x + arm, y, x + 2 * arm, y + h, 5 * unit, 5 * unit, Path.Direction.CW);
                Path across = new Path();
                across.addRoundRect(x, y + arm, x + w, y + 2 * arm, 5 * unit, 5 * unit, Path.Direction.CW);
                path.op(across, Path.Op.UNION);
                if (icons) {
                    pane.set(path);
                    glass(canvas, y, y + h, alpha, 0, 0, 0, unit);
                    shade(unit);
                } else {
                    canvas.drawPath(path, fill(BODY, alpha * .55f));
                    canvas.drawPath(path, line(RIM, alpha * .7f, 1.2f * unit));
                }
                for (int d = 4; d < 8; d++) {
                    int dx = d == 5 ? 1 : d == 7 ? -1 : 0, dy = d == 6 ? 1 : d == 4 ? -1 : 0;
                    triangle(canvas, cx + dx * arm, cy + dy * arm, dx, dy, arm * .24f, fill(held && button == d ? HOT : INK, ink));
                }
                paint.clearShadowLayer();
                continue;
            }
            if (icons) {
                pane(box, corner);
                int tint = kind != PEDAL ? HOT : button == 14 ? GAS : BRAKE;
                glass(canvas, box.top, box.bottom, alpha, tint, kind == PEDAL ? .16f : held ? .45f : 0, kind == PEDAL && held ? value : 0, unit);
                shade(unit);
                color = INK;
            } else {
                canvas.drawRoundRect(box, corner, corner, fill(held ? HELD : BODY, alpha * (held ? .8f : .55f)));
                if (kind == PEDAL) {
                    int tint = button == 14 ? GAS : BRAKE;
                    if (held) {
                        canvas.save();
                        canvas.clipRect(x, y + h * (1 - value), x + w, y + h);
                        canvas.drawRoundRect(box, corner, corner, fill(tint, alpha));
                        canvas.restore();
                    }
                    canvas.drawRoundRect(box, corner, corner, line(tint, alpha, 1.5f * unit));
                } else canvas.drawRoundRect(box, corner, corner, line(held ? HOT : RIM, alpha * (held ? 1 : .7f), 1.2f * unit));
            }
            if (button == 5 || button == 7) triangle(canvas, cx, cy, button == 5 ? 1 : -1, 0, Math.min(w, h) * .2f, fill(color, ink));
            else if (labels[i].equals("UP") || labels[i].equals("DOWN")) {
                float d = labels[i].equals("UP") ? -1 : 1, k = w * .32f, top = cy + d * w * .18f;
                line(color, ink, k * .32f);
                canvas.drawLine(cx - k, top - d * k * .45f, cx, top + d * k * .45f, paint);
                canvas.drawLine(cx, top + d * k * .45f, cx + k, top - d * k * .45f, paint);
                text(canvas, d < 0 ? "+" : "−", cx, cy - d * w * .32f, w * .5f, color, ink);
            } else if (icons && icon(canvas, labels[i], cx, cy, Math.min(w, round ? w : h * .55f) * (round ? .5f : .3f), ink)) {
                // drawn
            } else if (labels[i].isEmpty()) symbol(canvas, button, cx, cy, w * .42f, ink);
            else {
                float size = Math.max(9 * unit, Math.min(13 * unit, round ? w * .55f : 0));
                fill(color, ink).setTextSize(size);
                paint.setTypeface(Typeface.DEFAULT_BOLD);
                float wide = paint.measureText(labels[i]), space = (round ? 2 * w : w) * .84f;      // long words stay inside a small button
                text(canvas, labels[i], cx, cy, wide > space ? size * space / wide : size, color, ink);
            }
            paint.clearShadowLayer();
        }
        // A field can take longer than refresh() waits, while a disc loads for example. Look again until the guest has read the release.
        if (any && fingers == 0) postInvalidateDelayed(100);
    }
}
