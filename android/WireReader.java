package org.pipeknight.mobile;

import android.graphics.PixelFormat;
import android.media.Image;
import android.media.ImageReader;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.system.Os;
import java.io.BufferedWriter;
import java.io.File;
import java.io.FileWriter;

// The consumer thread owns all samples until its join.
// The two hold arms are diagnostics only, never latency or speed controls.
final class WireReader implements ImageReader.OnImageAvailableListener {
    private final String mode;
    private final long[] entered, ready, acquired, timestamp;
    private final int[] callback;
    private int callbacks, count, empty, errors, drained;
    private long stopped, joined, finished;

    WireReader(String mode, int limit) throws Exception {
        this(mode, limit, 13900);
    }

    WireReader(int limit) throws Exception {
        this("fifo", limit, 0);
    }

    private WireReader(String mode, int limit, int first) throws Exception {
        if (!mode.matches("(mailbox|fifo)(-hold)?") || limit <= first || limit > (first == 0 ? 30000 : 14900))
            throw new IllegalArgumentException("Invalid reader window");
        this.mode = mode;
        Os.setenv("PS2_PRESENT_MODE", mode.startsWith("fifo") ? "fifo" : "mailbox", true);
        int size = limit - first + 16;
        entered = new long[size];
        ready = new long[size];
        callback = new int[size];
        acquired = new long[size];
        timestamp = new long[size];
    }

    private void drain(ImageReader reader, int event) {
        int before = count;
        try {
            for (;;) {
                try (Image image = reader.acquireNextImage()) {
                    if (image == null) break;
                    long now = System.nanoTime();
                    if (count == acquired.length) { ++errors; continue; }
                    callback[count] = event;
                    acquired[count] = now;
                    timestamp[count++] = image.getTimestamp();
                }
            }
        } catch (RuntimeException e) {
            ++errors;
            android.util.Log.e("PS2Pilot", "Image acquisition failed", e);
        }
        if (event < 0) drained = count - before;
        else if (count == before) ++empty;
    }

    @Override public void onImageAvailable(ImageReader reader) {
        if (callbacks == entered.length) { ++errors; drain(reader, callbacks); return; }
        int i = callbacks++;
        entered[i] = System.nanoTime();
        if (i == 179 && mode.endsWith("-hold")) SystemClock.sleep(400);
        ready[i] = System.nanoTime();
        drain(reader, i);
    }

    void run(File dir, int fd, String card, int limit, Bundle result) throws Exception {
        HandlerThread thread = new HandlerThread("TestSurface");
        try (ImageReader reader = ImageReader.newInstance(640, 480, PixelFormat.RGBA_8888, 4)) {
            thread.start();
            try {
                reader.setOnImageAvailableListener(this, new Handler(thread.getLooper()));
                Pilot.screen(reader.getSurface());
                result.putString("result", Pilot.boot(fd, card, limit, true));
            } finally {
                stopped = System.nanoTime();
                Pilot.screen(null);
                reader.setOnImageAvailableListener(null, null);
                thread.quitSafely();
                thread.join();
                joined = System.nanoTime();
                drain(reader, -1);
                finished = System.nanoTime();
            }
        }
        result.putInt("presented", count);
        try (BufferedWriter trace = new BufferedWriter(new FileWriter(new File(dir, "rig-reader.txt")));
             BufferedWriter images = new BufferedWriter(new FileWriter(new File(dir, "rig-images.txt")))) {
            trace.write("R " + mode + " " + android.os.Process.myPid() + " " + callbacks + " " + empty
                    + " " + count + " " + drained + " " + errors + " " + stopped + " " + joined + " " + finished + "\n");
            for (int i = 0; i < callbacks; ++i)
                trace.write("C " + i + " " + entered[i] + " " + ready[i] + "\n");
            for (int i = 0; i < count; ++i) {
                trace.write("A " + callback[i] + " " + acquired[i] + " " + timestamp[i] + "\n");
                images.write(acquired[i] + "\n");
            }
        }
    }
}
