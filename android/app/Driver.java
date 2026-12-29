package org.pipeknight.mobile;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.os.PowerManager;
import android.provider.DocumentsContract;
import android.provider.OpenableColumns;
import android.view.*;
import android.widget.*;
import java.io.File;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.security.NoSuchAlgorithmException;

public final class Driver extends Activity implements SurfaceHolder.Callback {
    static { System.loadLibrary("driver"); }
    private static native String boot(int fd, String card, boolean vulkan, boolean racing, boolean skip, boolean half, int language);
    private static native void state(int mode);
    private static native void screen(Surface surface);
    private static native void note(String phone);
    private static native void input(int buttons, int steer, int left, int right, int brake, int gas);
    private static final String[] STEERING = {"stick", "tilt", "buttons"};

    /** The native code asks for the sum of the disc's boot program (game.hpp). */
    private static String digest(ByteBuffer program) throws NoSuchAlgorithmException { return Discs.digest(program); }

    private LinearLayout menu;
    private TouchView controls;
    private TextView message;
    private CheckBox vulkan, racing, skip, half;
    private Button steering;
    private boolean running, resumed, ready, ended, closing;
    private int keys, hat, left, right, stick = 128;
    private long backAt = -10000;

    private void send() { input(keys | hat, stick, left, right, 0, 0); }
    /** A controller was used: its owner needs no buttons on the screen until the next touch. */
    private void padInput() {
        TouchView.event(TouchView.OTHER_INPUT, 0, 0, 0, 0);
        controls.refresh();
        send();
    }
    private void update() {
        boolean active = ready && resumed && hasWindowFocus() && !closing;
        if (!active) {
            keys = hat = left = right = 0;
            stick = 128;
            send();
            controls.release();
        }
        controls.listen(active);
        state(closing ? 2 : active ? 1 : 0);
    }
    public void surfaceCreated(SurfaceHolder holder) { screen(holder.getSurface()); ready = true; update(); }
    public void surfaceChanged(SurfaceHolder holder, int format, int w, int h) { controls.release(); }
    public void surfaceDestroyed(SurfaceHolder holder) { ready = false; update(); screen(null); }
    public void onWindowFocusChanged(boolean focus) {
        super.onWindowFocusChanged(focus);
        if (focus && running) fullscreen();
        update();
    }
    protected void onResume() { super.onResume(); resumed = true; update(); }
    protected void onPause() { resumed = false; update(); super.onPause(); }
    public void onBackPressed() {
        if (!running) { finish(); return; }
        // A thumb at the edge of the screen can go back by accident in a race.
        long now = android.os.SystemClock.uptimeMillis();
        if (now - backAt > 3000) {
            backAt = now;
            Toast.makeText(this, "Go back again to quit", Toast.LENGTH_SHORT).show();
            return;
        }
        closing = true;
        update();
    }
    protected void onDestroy() {
        // Back at the disc picker can leave this process alive for the next launch.
        // Only a booted guest needs the irreversible native stop request.
        closing = running;
        state(running ? 2 : 0);
        super.onDestroy();
        // The native runtime is one boot per process. Let the guest flush its card first.
        if (ended) android.os.Process.killProcess(android.os.Process.myPid());
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private static int axis(float value) { return Math.max(0, Math.min(255, Math.round(255 * value))); }
    private void fullscreen() {
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN |
                View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE |
                View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }
    private TextView label(String text) {
        TextView t = new TextView(this);
        t.setText(text);
        t.setGravity(Gravity.CENTER);
        t.setTextColor(Color.WHITE);
        t.setBackgroundColor(0x90091524);
        return t;
    }
    private Button button(String text, View.OnClickListener action) {
        Button b = new Button(this);
        b.setText(text);
        b.setOnClickListener(action);
        menu.addView(b);
        return b;
    }
    private CheckBox option(String text, boolean checked) {
        CheckBox b = new CheckBox(this);
        b.setText(text);
        b.setChecked(checked);
        return b;
    }
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.rgb(10, 18, 30));
        setContentView(root);
        SurfaceView panel = new SurfaceView(this);
        panel.getHolder().addCallback(this);
        panel.getHolder().setFixedSize(640, 480);
        android.util.DisplayMetrics m = getResources().getDisplayMetrics();
        int w = Math.min(m.widthPixels, m.heightPixels * 4 / 3);
        root.addView(panel, new FrameLayout.LayoutParams(w, w * 3 / 4, Gravity.CENTER));
        controls = new TouchView(this);
        controls.setVisibility(View.GONE);
        root.addView(controls, new FrameLayout.LayoutParams(-1, -1));
        menu = new LinearLayout(this);
        menu.setOrientation(LinearLayout.VERTICAL);
        menu.setGravity(Gravity.CENTER);
        message = label(getTitle() + "\n" + BuildDisc.ABOUT);
        message.setPadding(dp(12), dp(8), dp(12), dp(8));
        menu.addView(message);
        LinearLayout options = new LinearLayout(this), pictures = new LinearLayout(this);
        vulkan = option("Vulkan", true);
        racing = option("Racing triggers", false);
        skip = option("Skip pictures to keep speed", true);
        options.addView(vulkan);
        options.addView(racing);
        TextView look = new TextView(this);
        look.setText("Buttons:");
        look.setPadding(dp(16), 0, 0, 0);
        RadioGroup looks = new RadioGroup(this);
        looks.setOrientation(LinearLayout.HORIZONTAL);
        controls.icons = getPreferences(MODE_PRIVATE).getBoolean("icons", true);
        for (int i = 0; i < 2; i++) {
            RadioButton choice = new RadioButton(this);
            choice.setId(i + 1);
            choice.setText(i == 0 ? "outlines" : "icons");
            choice.setChecked(controls.icons == (i == 1));
            looks.addView(choice);
        }
        looks.setOnCheckedChangeListener((g, id) -> {
            controls.icons = id == 2;
            getPreferences(MODE_PRIVATE).edit().putBoolean("icons", controls.icons).apply();
        });
        options.setGravity(Gravity.CENTER_VERTICAL);
        options.addView(look);
        options.addView(looks);
        pictures.addView(skip);
        half = option("Half the pictures (cooler phone)", getPreferences(MODE_PRIVATE).getBoolean("half", BuildDisc.HALF));
        half.setOnCheckedChangeListener((b, on) -> getPreferences(MODE_PRIVATE).edit().putBoolean("half", on).apply());
        pictures.addView(half);
        menu.addView(options);
        menu.addView(pictures);
        android.content.SharedPreferences saved = getPreferences(MODE_PRIVATE);
        steering = button("", v -> {
            int next = (saved.getInt("steering", 0) + 1) % STEERING.length;
            saved.edit().putInt("steering", next).apply();
            steering.setText("Touch steering: " + STEERING[next]);
        });
        steering.setText("Touch steering: " + STEERING[saved.getInt("steering", 0)]);
        String last = remembered(saved.getString("disc", null));
        if (last != null) button("Play " + last, v -> start(Uri.parse(saved.getString("disc", null))));
        // Begin in Downloads, not among the recent files of other apps.
        button("Choose ISO or CHD", v -> startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE).setType("*/*").putExtra(DocumentsContract.EXTRA_INITIAL_URI,
                        DocumentsContract.buildDocumentUri("com.android.externalstorage.documents", "primary:Download")), 7));
        File dir = getExternalFilesDir(null);
        if (dir != null) {
            File iso = new File(dir, "Disc.iso"), disc = iso.isFile() ? iso : new File(dir, "Disc.chd");
            if (disc.isFile()) button("Play installed disc", v -> start(Uri.fromFile(disc)));
            if (BuildDisc.BENCH && disc.isFile()) root.post(() -> start(Uri.fromFile(disc)));
        }
        if (report().isFile()) button("Test report", v -> showReport());
        ScrollView scroll = new ScrollView(this);
        scroll.addView(menu);
        root.addView(scroll, new FrameLayout.LayoutParams(-2, -2, Gravity.CENTER));
    }
    private File report() { return new File(getFilesDir(), "report.txt"); }
    /** The first lines of the report. No names, accounts, file names or times of day. */
    private void beginReport(boolean gpu, boolean fewer, boolean cool) {
        Display screen = getWindowManager().getDefaultDisplay();
        StringBuilder rates = new StringBuilder();
        for (Display.Mode m : screen.getSupportedModes())
            rates.append(' ').append(m.getPhysicalWidth()).append('x').append(m.getPhysicalHeight()).append('@').append(Math.round(m.getRefreshRate()));
        String chip = Build.VERSION.SDK_INT >= 31 ? Build.SOC_MANUFACTURER + " " + Build.SOC_MODEL : Build.HARDWARE;
        String text = getTitle() + " " + BuildDisc.VERSION + "\nPhone: " + Build.MANUFACTURER + " " + Build.MODEL + ", " + chip +
                ", Android " + Build.VERSION.RELEASE + "\nScreen modes:" + rates + "\nOptions: Vulkan " + gpu + ", skip pictures " + fewer +
                ", half the pictures " + cool + ", power saving " + ((PowerManager)getSystemService(POWER_SERVICE)).isPowerSaveMode() +
                ", game mode " + gameMode() + "\n";
        try (java.io.FileOutputStream out = new java.io.FileOutputStream(report())) { out.write(text.getBytes("UTF-8")); }
        catch (IOException e) { /* the game matters more */ }
    }
    /** 1 standard, 2 performance, 3 battery; 0 where the phone has none. */
    private int gameMode() {
        if (Build.VERSION.SDK_INT < 31) return 0;
        android.app.GameManager games = getSystemService(android.app.GameManager.class);
        return games == null ? 0 : games.getGameMode();
    }
    /** Battery and heat for the rows that the game writes every ten seconds. */
    private void tellPhone() {
        if (!running) return;
        Intent battery = registerReceiver(null, new android.content.IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        String text = "battery " + (battery == null ? "?" : battery.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) / 10f) + " C";
        PowerManager power = (PowerManager)getSystemService(POWER_SERVICE);
        if (Build.VERSION.SDK_INT >= 29) text += " heat " + power.getCurrentThermalStatus();
        if (Build.VERSION.SDK_INT >= 30) text += String.format(java.util.Locale.ROOT, " %.2f", power.getThermalHeadroom(0));
        note(text + " screen " + Math.round(getWindowManager().getDefaultDisplay().getRefreshRate()) + " Hz");
        controls.postDelayed(this::tellPhone, 10000);
    }
    private void showReport() {
        String text;
        try { text = new String(java.nio.file.Files.readAllBytes(report().toPath()), "UTF-8"); }
        catch (IOException e) { return; }
        // Why the last session ended, in Android's own numbers: 4 and 5 are crashes, 3 is low memory, 6 is a hang.
        if (Build.VERSION.SDK_INT >= 30)
            for (android.app.ApplicationExitInfo e : getSystemService(android.app.ActivityManager.class).getHistoricalProcessExitReasons(null, 0, 1))
                text += "Last exit: reason " + e.getReason() + ", status " + e.getStatus() + "\n";
        String whole = text;
        new android.app.AlertDialog.Builder(this).setTitle("Test report").setMessage(whole).setNegativeButton("Close", null)
                .setPositiveButton("Share", (d, w) -> startActivity(Intent.createChooser(new Intent(Intent.ACTION_SEND)
                        .setType("text/plain").putExtra(Intent.EXTRA_TEXT, whole), null))).show();
    }
    /** The name of the disc chosen last time, or null when it is gone or may not be read any more. */
    private String remembered(String disc) {
        if (disc == null) return null;
        try (android.database.Cursor row = getContentResolver().query(Uri.parse(disc), new String[] {OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            return row != null && row.moveToFirst() ? row.getString(0) : null;
        } catch (RuntimeException e) { return null; }
    }
    /** Keep the permission for the chosen file, so that the next start needs one tap. Not every file provider allows it. */
    private void remember(Uri disc) {
        android.content.ContentResolver files = getContentResolver();
        try { files.takePersistableUriPermission(disc, Intent.FLAG_GRANT_READ_URI_PERMISSION); }
        catch (SecurityException e) { return; }
        for (android.content.UriPermission old : files.getPersistedUriPermissions())
            if (!old.getUri().equals(disc)) files.releasePersistableUriPermission(old.getUri(), Intent.FLAG_GRANT_READ_URI_PERMISSION);
        getPreferences(MODE_PRIVATE).edit().putString("disc", disc.toString()).apply();
    }
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == 7 && result == RESULT_OK && data != null && data.getData() != null) {
            remember(data.getData());
            start(data.getData());
        }
    }
    private void start(Uri uri) {
        if (running || ended) return;
        running = true;
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        boolean gpu = vulkan.isChecked(), triggers = racing.isChecked(), fewer = skip.isChecked(), cool = half.isChecked();
        int language = Discs.language(java.util.Locale.getDefault().getLanguage());
        menu.setVisibility(View.GONE);
        fullscreen();
        controls.begin(STEERING[getPreferences(MODE_PRIVATE).getInt("steering", 0)]);
        update();
        beginReport(gpu, fewer, cool);
        tellPhone();
        new Thread(null, () -> {
            String reason;
            try (ParcelFileDescriptor file = getContentResolver().openFileDescriptor(uri, "r")) {
                if (file == null) throw new IOException();
                File card = new File(getFilesDir(), "card.ps2");
                try { NewCard.put(getAssets().open("card.bin"), card); }
                catch (IOException e) { /* the game formats a blank card itself */ }
                reason = boot(file.getFd(), card.getPath(), gpu, triggers, fewer, cool, language);
            } catch (Exception e) {
                reason = "Could not read the disc image. Choose a local file.";
            }
            String result = reason;
            runOnUiThread(() -> {
                running = false;
                ended = true;
                if (isDestroyed()) { android.os.Process.killProcess(android.os.Process.myPid()); return; }
                if (closing) { finish(); return; }
                getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                controls.setVisibility(View.GONE);
                menu.removeAllViews();
                message.setText(result);
                menu.addView(message);
                button("Test report", v -> showReport());
                button("Close", v -> finish());
                menu.setVisibility(View.VISIBLE);
            });
        }, "Guest", 16 * 1024 * 1024).start();
    }

    public boolean dispatchKeyEvent(KeyEvent e) {
        if (!running) return super.dispatchKeyEvent(e);
        int bit;
        switch (e.getKeyCode()) {
            case KeyEvent.KEYCODE_BUTTON_SELECT: bit = 1; break;
            case KeyEvent.KEYCODE_BUTTON_THUMBL: bit = 2; break;
            case KeyEvent.KEYCODE_BUTTON_THUMBR: bit = 4; break;
            case KeyEvent.KEYCODE_BUTTON_START: bit = 8; break;
            case KeyEvent.KEYCODE_DPAD_UP: bit = 16; break;
            case KeyEvent.KEYCODE_DPAD_RIGHT: bit = 32; break;
            case KeyEvent.KEYCODE_DPAD_DOWN: bit = 64; break;
            case KeyEvent.KEYCODE_DPAD_LEFT: bit = 128; break;
            case KeyEvent.KEYCODE_BUTTON_L1: bit = 1024; break;
            case KeyEvent.KEYCODE_BUTTON_R1: bit = 2048; break;
            case KeyEvent.KEYCODE_BUTTON_Y: bit = 4096; break;
            case KeyEvent.KEYCODE_BUTTON_B: bit = 8192; break;
            case KeyEvent.KEYCODE_BUTTON_A: bit = 16384; break;
            case KeyEvent.KEYCODE_BUTTON_X: bit = 32768; break;
            case KeyEvent.KEYCODE_BUTTON_L2:
            case KeyEvent.KEYCODE_BUTTON_R2:
                boolean lt = e.getKeyCode() == KeyEvent.KEYCODE_BUTTON_L2;
                InputDevice device = e.getDevice();
                if (device != null && (device.getMotionRange(lt ? MotionEvent.AXIS_LTRIGGER : MotionEvent.AXIS_RTRIGGER) != null ||
                                       device.getMotionRange(lt ? MotionEvent.AXIS_BRAKE : MotionEvent.AXIS_GAS) != null)) return true;
                int value = e.getAction() == KeyEvent.ACTION_DOWN ? 255 : 0;
                if (lt) left = value; else right = value;
                padInput();
                return true;
            default: return super.dispatchKeyEvent(e);
        }
        if (e.getAction() == KeyEvent.ACTION_DOWN) keys |= bit; else keys &= ~bit;
        padInput();
        return true;
    }
    public boolean onGenericMotionEvent(MotionEvent e) {
        if (!running || !e.isFromSource(InputDevice.SOURCE_JOYSTICK)) return super.onGenericMotionEvent(e);
        stick = axis((1 + e.getAxisValue(MotionEvent.AXIS_X)) / 2);
        float x = e.getAxisValue(MotionEvent.AXIS_HAT_X), y = e.getAxisValue(MotionEvent.AXIS_HAT_Y);
        hat = (x < -.5 ? 128 : x > .5 ? 32 : 0) | (y < -.5 ? 16 : y > .5 ? 64 : 0);
        InputDevice device = e.getDevice();
        if (device != null && (device.getMotionRange(MotionEvent.AXIS_LTRIGGER) != null || device.getMotionRange(MotionEvent.AXIS_BRAKE) != null))
            left = axis(Math.max(e.getAxisValue(MotionEvent.AXIS_LTRIGGER), e.getAxisValue(MotionEvent.AXIS_BRAKE)));
        if (device != null && (device.getMotionRange(MotionEvent.AXIS_RTRIGGER) != null || device.getMotionRange(MotionEvent.AXIS_GAS) != null))
            right = axis(Math.max(e.getAxisValue(MotionEvent.AXIS_RTRIGGER), e.getAxisValue(MotionEvent.AXIS_GAS)));
        // A resting stick drifts. That is nobody using it.
        if (hat != 0 || left > 20 || right > 20 || Math.abs(stick - 128) > 30) padInput(); else send();
        return true;
    }
}
