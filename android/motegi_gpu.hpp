// Included inside the private GPU translation unit. Calibration is outside
// the measured interval, with the queue already drained at both boundaries.
WGPUTexture motegi_targets[3]{};
WGPUQuerySet motegi_queries=nullptr;
WGPUBuffer motegi_resolve=nullptr,motegi_read[motegi::slots]{};

WGPUTexture motegi_texture(){
    auto& t=motegi_targets[g_field%3];
    if(!t){
        WGPUTextureDescriptor d=WGPU_TEXTURE_DESCRIPTOR_INIT;
        d.format=g_surface_format;
        d.size={g_surface_width,g_surface_height,1};
        d.usage=WGPUTextureUsage_RenderAttachment;
        t=wgpuDeviceCreateTexture(g_device,&d);
    }
    wgpuTextureAddRef(t);
    return t;
}

void motegi_calibrate(unsigned index){
    if(!motegi_queries){motegi::bad=true;return;}
    WGPUBuffer data=make_buffer(16,WGPUBufferUsage_MapRead | WGPUBufferUsage_CopyDst);
    for(auto& row:motegi::anchor[index]){
        WGPUCommandEncoder enc=wgpuDeviceCreateCommandEncoder(g_device,nullptr);
        WGPUPassTimestampWrites writes=WGPU_PASS_TIMESTAMP_WRITES_INIT;
        writes.querySet=motegi_queries;
        writes.beginningOfPassWriteIndex=0;
        writes.endOfPassWriteIndex=1;
        WGPUComputePassDescriptor d=WGPU_COMPUTE_PASS_DESCRIPTOR_INIT;
        d.timestampWrites=&writes;
        auto pass=wgpuCommandEncoderBeginComputePass(enc,&d);
        wgpuComputePassEncoderEnd(pass);
        wgpuComputePassEncoderRelease(pass);
        wgpuCommandEncoderResolveQuerySet(enc,motegi_queries,0,2,motegi_resolve,0);
        wgpuCommandEncoderCopyBufferToBuffer(enc,motegi_resolve,0,data,0,16);
        auto cmd=wgpuCommandEncoderFinish(enc,nullptr);
        bool mapped=false;
        WGPUBufferMapCallbackInfo cb=WGPU_BUFFER_MAP_CALLBACK_INFO_INIT;
        cb.mode=WGPUCallbackMode_AllowProcessEvents;
        cb.userdata1=&mapped;
        cb.callback=[](WGPUMapAsyncStatus s,WGPUStringView,void* p,void*){
            *static_cast<bool*>(p)=s==WGPUMapAsyncStatus_Success;
        };
        row.before=motegi::now();
        wgpuQueueSubmit(g_queue,1,&cmd);
        wgpuBufferMapAsync(data,WGPUMapMode_Read,0,16,cb);
        wgpuDevicePoll(g_device,true,nullptr);
        row.after=motegi::now();
        const void* src=mapped?wgpuBufferGetConstMappedRange(data,0,16):nullptr;
        if(src){
            std::uint64_t t[2];
            std::memcpy(t,src,16);
            row.start=t[0];row.end=t[1];
        }else motegi::bad=true;
        if(mapped) wgpuBufferUnmap(data);
        wgpuCommandBufferRelease(cmd);
        wgpuCommandEncoderRelease(enc);
    }
    wgpuBufferRelease(data);
}

extern "C" void motegi_boundary(unsigned f){
    auto& p=motegi::pictures[f-motegi::first];
    p.fence=motegi::now();
    wgpuDevicePoll(g_device,true,nullptr);
    p.finished=motegi::now();
    if(motegi::detail && f==motegi::first) motegi_calibrate(0);
}
extern "C" void motegi_shutdown(){
    if(motegi_queries){
        motegi_calibrate(1);
        for(unsigned i=0;i<motegi::slots;++i){
            auto& p=motegi::pictures[i];
            if(p.complete){
                auto* src=wgpuBufferGetConstMappedRange(motegi_read[i],0,32);
                if(src) std::memcpy(p.ticks,src,32);
                else motegi::bad=true;
                wgpuBufferUnmap(motegi_read[i]);
            }
            wgpuBufferRelease(motegi_read[i]);
        }
        wgpuBufferRelease(motegi_resolve);
        wgpuQuerySetRelease(motegi_queries);
    }
    for(auto t:motegi_targets) if(t) wgpuTextureRelease(t);
}
