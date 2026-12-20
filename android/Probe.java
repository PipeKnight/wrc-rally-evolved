package org.pipeknight.mobile;

import android.app.Instrumentation;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.graphics.Bitmap;
import android.media.ImageReader;
import android.graphics.PixelFormat;
import android.os.Handler;
import android.os.HandlerThread;
import java.util.concurrent.atomic.AtomicInteger;
import java.io.*;
import java.nio.ByteBuffer;

// Self-instrumentation for local test builds. Always use a separate memory card.
public final class Probe extends Instrumentation {
    private Bundle args;
    private File dir;
    private native void textureControl(boolean disable, int budget);
    private native void setup(int[] sequence,String dir,int fastUntil,boolean record,boolean raster,boolean worker,int trace,boolean waits,int tile,int strips,boolean point,boolean quad,boolean native32,boolean geometry,boolean submit);
    public void onCreate(Bundle b) { args=b; start(); }
    public void onStart(){
        Bundle result=new Bundle();
        result.putInt("pid",android.os.Process.myPid());
        int status=1;
        try {
            dir=getTargetContext().getExternalFilesDir(null);
            if(dir==null) throw new IOException("missing storage");
            int limit=Integer.parseInt(args.getString("limit","500"));
            if(limit<100 || limit>20000) throw new IllegalArgumentException("bad duration");
            // Remove only checkpoints this run can produce. Never reuse a previous
            // stage screenshot after an early exit or a slow run.
            for(int f=500; f<=limit; f+=500) clearFrame(f);
            clearFrame(limit-1);
            String script=args.getString("pad","");
            String[] parts=script.isEmpty()?new String[0]:script.split(",");
            if(parts.length%3!=0 || parts.length>600) throw new IllegalArgumentException("invalid steps");
            int[] presses=new int[parts.length];
            for(int i=0;i<parts.length;i++) presses[i]=Integer.parseInt(parts[i]);
            File card=new File(getTargetContext().getCacheDir(),"probe.ps2");
            if(card.exists() && !card.delete()) throw new IOException("stale test card");
            try(ParcelFileDescriptor file=ParcelFileDescriptor.open(new File(dir,"Disc.iso"),ParcelFileDescriptor.MODE_READ_ONLY)){
                Pilot.state(1);
                int fast=Integer.parseInt(args.getString("fastUntil","0"));
                if(fast<0 || fast>limit-100) throw new IllegalArgumentException("bad timing boundary");
                int trace=Integer.parseInt(args.getString("trace","0"));
                if(trace<0 || trace+8>limit) throw new IllegalArgumentException("bad tracing window");
                File traceFile=new File(dir,"passes.txt");
                if(trace>0 && traceFile.isFile() && !traceFile.delete()) throw new IOException("stale trace");
                setup(presses,dir.getPath(),fast,"1".equals(args.getString("record")),
                      "1".equals(args.getString("raster")),"1".equals(args.getString("worker")),trace,"1".equals(args.getString("waits")),Integer.parseInt(args.getString("tile","0")),Integer.parseInt(args.getString("strips","-1")),"1".equals(args.getString("point")),"1".equals(args.getString("quad")),"1".equals(args.getString("native32")),"1".equals(args.getString("geometry")),"1".equals(args.getString("submit")));
                if ("1".equals(args.getString("textureStats"))) textureControl("1".equals(args.getString("noTextureCache")),Integer.parseInt(args.getString("textureMiB","32")));
                boolean direct=BuildDisc.VULKAN && !"1".equals(args.getString("cpu")) && !"1".equals(args.getString("readback"));
                HandlerThread thread=new HandlerThread("TestSurface");
                AtomicInteger count=new AtomicInteger();
                try(ImageReader reader=direct?ImageReader.newInstance(640,480,PixelFormat.RGBA_8888,4):null) {
                    if(direct){
                        thread.start();
                        reader.setOnImageAvailableListener(r->{
                            try(android.media.Image image=r.acquireNextImage()){
                                if(image!=null) count.incrementAndGet();
                            }
                        },new Handler(thread.getLooper()));
                        Pilot.screen(reader.getSurface());
                    }
                result.putString("result",Pilot.boot(file.getFd(),card.getPath(),limit,!"1".equals(args.getString("cpu"))));
                }finally{
                    Pilot.screen(null);
                    thread.quitSafely();
                    result.putInt("presented",count.get());
                }
            }
            status="frame limit reached".equalsIgnoreCase(result.getString("result")) ? 0 : 1;
        }catch(Exception e){result.putString("failure",e.toString());}
        finish(status,result);
    }
    private void clearFrame(int field) throws IOException {
        File checkpoint=new File(dir,"test-"+field+".png");
        if(checkpoint.isFile() && !checkpoint.delete()) throw new IOException("stale frame "+field);
    }
    public void frame(int f,int w,int h,ByteBuffer bytes){
        Bitmap b=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        b.setHasAlpha(false);
        b.copyPixelsFromBuffer(bytes);
        try(FileOutputStream file=new FileOutputStream(new File(dir,"test-"+f+".png"))){
            b.compress(Bitmap.CompressFormat.PNG,100,file);
        }catch(IOException e){android.util.Log.w("PS2Pilot","frame capture failed");}
        finally {b.recycle();}
    }
}
