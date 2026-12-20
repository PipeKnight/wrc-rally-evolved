#pragma once
#include "mobile_geometry.hpp"

// Device thread only, before command submission. Keep one fixed arena.
// Offsets in bytes for mesh i are i*sizeof(Mesh) for Sint16x4 and
// i*sizeof(Mesh)+offsetof(Mesh,indices) for Uint16. Nothing is bound for
// drawing yet. Publication only confirms that writes have been enqueued.
namespace mobile_geometry {
struct DeviceArena {
    WGPUBuffer buffer=nullptr;
    unsigned submitted=0,writes=0;
    bool closed=false;
    void sync(WGPUDevice device,WGPUQueue queue) {
        if(closed)return;
        const bool finished=objects.done.load(std::memory_order_acquire);
        const auto limit=objects.ready.load(std::memory_order_acquire);
        if(limit>submitted){
            if(!buffer){
                WGPUBufferDescriptor d=WGPU_BUFFER_DESCRIPTOR_INIT;
                d.size=sizeof objects.slots;
                d.usage=WGPUBufferUsage_CopyDst|WGPUBufferUsage_Vertex|WGPUBufferUsage_Index;
                buffer=wgpuDeviceCreateBuffer(device,&d);
                if(!buffer){
                    std::fprintf(stderr,"[object-gpu] allocation failed\n");
                    closed=true;
                    return;
                }
            }
            wgpuQueueWriteBuffer(queue,buffer,submitted*sizeof(Mesh),
                objects.slots+submitted,(limit-submitted)*sizeof(Mesh));
            submitted=limit;
            objects.resident.store(submitted,std::memory_order_release);
            ++writes;
        }
        if(finished) {
            std::fprintf(stderr,"[object-gpu] submitted=%u bytes=%zu writes=%u capacity=%zu\n",
                submitted,submitted*sizeof(Mesh),writes,sizeof objects.slots);
            if(buffer)wgpuBufferRelease(buffer);
            buffer=nullptr;
            closed=true;
        }
    }
};
inline DeviceArena arena;
}
