package org.pipeknight.mobile;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.view.*;
import android.widget.*;
import java.io.*;

public final class Pilot extends Activity implements SurfaceHolder.Callback {
    static { System.loadLibrary("pilot"); }
    static native String boot(int fd,String card,int limit,boolean gpu);
    static native void screen(Surface surface);
    static native void state(int mode);
    static native void event(int id,int type,int x,int y);
    static native void buttons(int keys,int steer,int throttle,int brake);
    private boolean running, resumed, ready, ended;
    private Button pick, staged, drive;
    private static native void demo(int[] keys,int until);
    private boolean testDrive, benchmark;
    private static native void workers(boolean enabled,boolean geometry,boolean native32);
    private CheckBox parallel,optimized;
    private android.widget.CheckBox renderer;
    private TextView message;
    private int keys, steer=128, throttle, brake;
    private int dp(int value){ return Math.round(value*getResources().getDisplayMetrics().density); }
    private void update(){
        if(!resumed || !ready || !hasWindowFocus()){
            keys=throttle=brake=0;steer=128;
            state(0);
        } else state(1);
    }
    private void send(){ buttons(keys,steer,throttle,brake); }
    public void surfaceCreated(SurfaceHolder h){screen(h.getSurface());ready=true;update();}
    public void surfaceChanged(SurfaceHolder h,int f,int w,int z){event(0,-1,0,0);}
    public void surfaceDestroyed(SurfaceHolder h){ready=false;update();screen(null);}
    public void onWindowFocusChanged(boolean focus){super.onWindowFocusChanged(focus);update();}
    protected void onResume(){super.onResume();resumed=true;update();}
    protected void onPause(){resumed=false;update();super.onPause();}
    protected void onDestroy(){state(2);super.onDestroy();if(running || ended) android.os.Process.killProcess(android.os.Process.myPid());}
    private Button control(String label,int mask){
        Button b=new Button(this);
        b.setText(label); b.setTextSize(11); b.setMinWidth(0); b.setMinimumWidth(0);
        b.setAlpha(0.65f);
        b.setOnTouchListener((v,e)->{
            switch(e.getActionMasked()){
                case MotionEvent.ACTION_DOWN:keys|=mask;v.setPressed(true);break;
                case MotionEvent.ACTION_UP:case MotionEvent.ACTION_CANCEL:keys&=~mask;v.setPressed(false);break;
            }
            send();return true;
        });return b;
    }
    protected void onCreate(Bundle b){
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        FrameLayout root=new FrameLayout(this);
        root.setBackgroundColor(Color.rgb(10,18,30));setContentView(root);
        SurfaceView panel=new SurfaceView(this);
        panel.getHolder().addCallback(this);
        if(getIntent().getBooleanExtra("qa",false) && getIntent().getBooleanExtra("nativeSurface",false))
            panel.getHolder().setFixedSize(640,480);
        android.util.DisplayMetrics m=getResources().getDisplayMetrics();
        int w=Math.min(m.widthPixels,m.heightPixels*4/3);
        root.addView(panel,new FrameLayout.LayoutParams(w,w*3/4,Gravity.CENTER));
        View touch=new View(this);
        touch.setOnTouchListener((v,e)->{
            int a=e.getActionMasked();
            if(a==MotionEvent.ACTION_CANCEL){event(0,-1,0,0);return true;}
            boolean move=a==MotionEvent.ACTION_MOVE;
            int op=move?1:(a==MotionEvent.ACTION_UP || a==MotionEvent.ACTION_POINTER_UP?2:0);
            for(int i=0;i<e.getPointerCount();i++)
                if(move || i==e.getActionIndex()) event(e.getPointerId(i),op,
                    (int)(10000*e.getX(i)/v.getWidth()),(int)(10000*e.getY(i)/v.getHeight()));
            return true;
        });
        root.addView(touch);
        LinearLayout row=new LinearLayout(this);
        String[] names={"Left","Up","Down","Right","Back","X","Start"};
        int[] bits={128,16,64,32,8192,16384,8};
        for(int i=0;i<bits.length;i++) row.addView(control(names[i],bits[i]),new LinearLayout.LayoutParams(0,dp(45),1));
        root.addView(row,new FrameLayout.LayoutParams(-1,dp(45),Gravity.TOP));
        String[] zones={"Drag to steer","Brake ↑","Gas ↑"};
        LinearLayout foot=new LinearLayout(this);
        for(int i=0;i<3;i++){
            TextView t=new TextView(this);t.setText(zones[i]);t.setTextColor(Color.WHITE);
            t.setBackgroundColor(0x70081522);t.setGravity(Gravity.CENTER);
            foot.addView(t,new LinearLayout.LayoutParams(0,dp(27),i==0?2:1));
        }
        root.addView(foot,new FrameLayout.LayoutParams(-1,dp(27),Gravity.BOTTOM));
        LinearLayout center=new LinearLayout(this);
        center.setOrientation(LinearLayout.VERTICAL);center.setGravity(Gravity.CENTER);
        message=new TextView(this);message.setTextColor(Color.WHITE);message.setGravity(Gravity.CENTER);
        message.setTextSize(17);message.setBackgroundColor(0xdd0a121e);message.setPadding(20,18,20,18);
        message.setText(getTitle()+"\nPrivate Android pilot · "+BuildDisc.ID+"\nChoose the same local PS2 ISO used to prepare this build.");
        center.addView(message);
        renderer=new android.widget.CheckBox(this);
        renderer.setText("Vulkan graphics");
        renderer.setTextColor(Color.WHITE);
        renderer.setChecked(BuildDisc.VULKAN && !getIntent().getBooleanExtra("cpu",false));
        LinearLayout modes=new LinearLayout(this);
        modes.addView(renderer);
        if(BuildDisc.VULKAN) center.addView(modes);
        parallel=new CheckBox(this);
        parallel.setText("Parallel Vulkan rendering");
        parallel.setTextColor(Color.WHITE);
        parallel.setChecked(!getIntent().getBooleanExtra("inline",false));
        modes.addView(parallel);
        if(BuildDisc.VULKAN && BuildDisc.NATIVE32){
            optimized=new CheckBox(this);
            optimized.setText("Optimized 32-bit shading (test)");
            optimized.setTextColor(Color.WHITE);
            optimized.setChecked(getIntent().getBooleanExtra("native32",false));
            center.addView(optimized);
        }
        pick=new Button(this);pick.setText("Choose ISO");
        pick.setOnClickListener(v->{
            if(ended){finish();return;}
            Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*").addCategory(Intent.CATEGORY_OPENABLE);
            startActivityForResult(intent,7);
        });
        center.addView(pick);
        root.addView(center,new FrameLayout.LayoutParams(-2,-2,Gravity.CENTER));
        File dir=getExternalFilesDir(null);
        if(dir!=null){
            File disc=new File(dir,"Disc.iso");
            if(disc.isFile()){
                if(getIntent().getBooleanExtra("qa",false)) {
                    testDrive=getIntent().getBooleanExtra("drive",false);
                    benchmark=testDrive && getIntent().getBooleanExtra("benchmark",false);
                    start(Uri.fromFile(disc),true);
                }
                else {
                    staged=new Button(this);
                    staged.setText("Play installed disc");
                    staged.setOnClickListener(v->start(Uri.fromFile(disc),false));
                    center.addView(staged);
                    drive=new Button(this);
                    drive.setText("Test drive · automatic menus · no saves");
                    drive.setOnClickListener(v->{testDrive=true;start(Uri.fromFile(disc),true);});
                    center.addView(drive);
                }
            }
        }
    }
    protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==7 && result==RESULT_OK && data!=null && data.getData()!=null && !running) start(data.getData(),false);
    }
    private void start(Uri uri,boolean qa){
        if(running || ended)return;
        if(staged!=null)staged.setVisibility(View.GONE);
        if(drive!=null)drive.setVisibility(View.GONE);
        final boolean gpu=renderer.isChecked();renderer.setVisibility(View.GONE);
        workers(gpu && parallel.isChecked(),benchmark && getIntent().getBooleanExtra("geometry",false),
                gpu && optimized!=null && optimized.isChecked());
        if(optimized!=null) optimized.setVisibility(View.GONE);
        parallel.setVisibility(View.GONE);
        running=true; pick.setVisibility(View.GONE);message.setVisibility(View.GONE);
        new Thread(null,()->{
            String reason;
            try(ParcelFileDescriptor file=getContentResolver().openFileDescriptor(uri,"r")){
                File card=new File(getFilesDir(),qa?"test.ps2":"pilot.ps2");
                if(testDrive){
                    card=new File(getCacheDir(),"drive.ps2");
                    if(card.exists() && !card.delete()) throw new IOException("cannot prepare disposable card");
                    demo(benchmark?Drive.BENCH:Drive.STEPS,Drive.UNTIL);
                }
                try{reason=boot(file.getFd(),card.getPath(),benchmark?Drive.LIMIT:0,gpu);}
                finally{if(testDrive && card.isFile())card.delete();}
            } catch(Exception e){reason="Could not open this ISO. Use a local file.";}
            final String result=reason;
            runOnUiThread(()->{
                if(benchmark){finish();return;}
                running=false;ended=true;message.setText(result);message.setVisibility(View.VISIBLE);
                pick.setText("Close");pick.setVisibility(View.VISIBLE);
            });
        },"Guest",16*1024*1024).start();
    }
    public boolean dispatchKeyEvent(KeyEvent e){
        int key=e.getKeyCode(),bit=0;
        switch(key){
            case 19:bit=16;break; case 20:bit=64;break;case 21:bit=128;break;case 22:bit=32;break;
            case 96:bit=16384;break;case 97:bit=8192;break;case 99:bit=32768;break;case 100:bit=4096;break;
            case 108:bit=8;break;case 109:bit=1;break;case 102:bit=1024;break;case 103:bit=2048;break;
        }
        if(bit==0 || !running)return super.dispatchKeyEvent(e);
        if(e.getAction()==KeyEvent.ACTION_DOWN) keys|=bit;else keys&=~bit;
        send();return true;
    }
    private int axis(float value){return Math.max(0,Math.min(255,Math.round(value*255)));}
    public boolean onGenericMotionEvent(MotionEvent e){
        if(!e.isFromSource(InputDevice.SOURCE_JOYSTICK))return super.onGenericMotionEvent(e);
        steer=axis((e.getAxisValue(MotionEvent.AXIS_X)+1)/2);
        throttle=axis(e.getAxisValue(MotionEvent.AXIS_RTRIGGER));
        brake=axis(e.getAxisValue(MotionEvent.AXIS_LTRIGGER));send();return true;
    }
}
