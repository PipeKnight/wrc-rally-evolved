package org.pipeknight.mobile;

import android.app.Activity;
import android.app.KeyguardManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.graphics.PixelFormat;
import android.media.Image;
import android.media.ImageReader;
import android.os.Bundle;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.WindowManager;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

// Activity shared by all four probe cells. Keep the display state fixed
// without changing system settings. The stock Pilot activity is separate.
public final class Motegi extends Activity implements SurfaceHolder.Callback {
    // Each verification cell has a fresh instrumentation process. A vendor
    // launcher can reject an intent without throwing or starting the activity.
    private static final CountDownLatch ready=new CountDownLatch(1);
    private static volatile Motegi started;
    private static volatile String request;
    private volatile Surface surface;
    private volatile boolean lost,focused;
    private volatile Runnable interrupt;
    void watch(Runnable action){
        interrupt=action;
        if(!valid()) action.run();
    }
    private void invalidate(){
        lost=true;
        Runnable action=interrupt;
        if(action!=null) action.run();
    }
    // Keep an independent record of UI callbacks. Android's system log can
    // discard individual INFO messages even while the observer is running.
    private final StringBuilder callbacks=new StringBuilder();
    private synchronized void event(String label){
        callbacks.append('|').append(System.nanoTime()).append(':').append(label);
        android.util.Log.i("PS2Pilot","Motegi "+label);
    }
    synchronized String launchTrace(){
        return android.os.Process.myPid()+":"+getIntent().getStringExtra("motegiLaunch")+callbacks;
    }
    static Motegi launch(Context context,String token) throws InterruptedException {
        if(context.getSystemService(KeyguardManager.class).isKeyguardLocked())
            throw new IllegalStateException("Unlock the phone for the Motegi foreground test");
        if(token==null || !token.matches("[0-9a-f]{24}"))
            throw new IllegalArgumentException("Expected a fresh Motegi launch id");
        request=token;
        android.util.Log.i("PS2Pilot","Motegi waiting "+token);
        if(!ready.await(20,TimeUnit.SECONDS) || started==null || !started.valid())
            throw new IllegalStateException("Motegi launch, focus or 640x480 surface timed out");
        request=null;
        return started;
    }
    public void onCreate(Bundle state){
        super.onCreate(state);
        String expected=request;
        if(expected==null || started!=null || !expected.equals(getIntent().getStringExtra("motegiLaunch")) ||
           getSystemService(KeyguardManager.class).isKeyguardLocked()){
            finish();
            return;
        }
        started=this;
        event("created");
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        SurfaceView view=new SurfaceView(this);
        SurfaceHolder holder=view.getHolder();
        holder.setFormat(PixelFormat.RGBA_8888);
        holder.setFixedSize(640,480);
        holder.addCallback(this);
        setContentView(view);
    }
    public void surfaceCreated(SurfaceHolder holder){}
    public void onWindowFocusChanged(boolean value){
        super.onWindowFocusChanged(value);
        if(focused && !value) invalidate();
        focused=value;
        event("focus "+value);
        if(valid()) ready.countDown();
    }
    public void surfaceChanged(SurfaceHolder holder,int format,int width,int height){
        event("surface "+width+"x"+height+" "+holder.getSurface().isValid());
        if(width==640 && height==480 && holder.getSurface().isValid()){
            surface=holder.getSurface();
            if(valid()) ready.countDown();
        }else if(surface!=null) invalidate();
    }
    public void surfaceDestroyed(SurfaceHolder holder){invalidate();event("destroyed");}
    Surface target(){return surface;}
    boolean valid(){return !lost && focused && surface!=null && surface.isValid();}

    // Sample power and the last layer history before the launcher transition.
    // The host can only release the current, already drained process.
    void holdForSnapshots(String token) throws InterruptedException {
        CountDownLatch released=new CountDownLatch(1);
        BroadcastReceiver receiver=new BroadcastReceiver(){
            public void onReceive(Context context,Intent intent){
                if(token.equals(intent.getStringExtra("motegiRelease"))) released.countDown();
            }
        };
        IntentFilter filter=new IntentFilter(getPackageName()+".MOTEGI_RELEASE");
        if(android.os.Build.VERSION.SDK_INT>=33)
            registerReceiver(receiver,filter,"android.permission.DUMP",null,Context.RECEIVER_EXPORTED);
        else registerReceiver(receiver,filter,"android.permission.DUMP",null);
        try {
            android.util.Log.i("PS2Pilot","Motegi drained "+token);
            if(!released.await(20,TimeUnit.SECONDS) || !valid())
                throw new IllegalStateException("Motegi snapshot handshake failed");
        } finally {
            unregisterReceiver(receiver);
        }
    }

    // The listener has exclusive access until its HandlerThread is joined.
    // An event may cover multiple buffers; don't close the reader before drain.
    static final class Buffers implements ImageReader.OnImageAvailableListener {
        final long[] acquired=new long[7001];
        int count,errors;
        public void onImageAvailable(ImageReader reader){
            try{
                for(;;){
                    try(Image image=reader.acquireNextImage()){
                        if(image==null) return;
                        if(count==acquired.length) ++errors;
                        else acquired[count++]=System.nanoTime();
                    }
                }
            }catch(RuntimeException e){
                ++errors;
                android.util.Log.e("PS2Pilot","Motegi acquisition failed",e);
            }
        }
    }
}
