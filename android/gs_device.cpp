// Standalone capabilities check for an ordered integer color/depth pass.
// Build with the staged NDK, API 28. No game data or Android surface needed.
#include <vulkan/vulkan.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

static void check(VkResult result,const char* operation){
    if(result==VK_SUCCESS) return;
    std::fprintf(stderr,"%s: %d\n",operation,int(result));
    std::exit(1);
}

int main(){
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.pApplicationName="GS capabilities";
    app.apiVersion=VK_API_VERSION_1_1;
    VkInstanceCreateInfo ci{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    ci.pApplicationInfo=&app;
    VkInstance instance{};
    check(vkCreateInstance(&ci,nullptr,&instance),"instance");
    uint32_t count=0;
    check(vkEnumeratePhysicalDevices(instance,&count,nullptr),"device count");
    if(!count) return 2;
    std::vector<VkPhysicalDevice> devices(count);
    check(vkEnumeratePhysicalDevices(instance,&count,devices.data()),"devices");
    for(auto gpu:devices){
        uint32_t n=0;
        check(vkEnumerateDeviceExtensionProperties(gpu,nullptr,&n,nullptr),"extension count");
        std::vector<VkExtensionProperties> exts(n);
        check(vkEnumerateDeviceExtensionProperties(gpu,nullptr,&n,exts.data()),"extensions");
        auto has=[&](const char* name){
            for(const auto& ext:exts) if(!std::strcmp(ext.extensionName,name)) return true;
            return false;
        };
        const bool ext=has("VK_EXT_rasterization_order_attachment_access");
        const bool arm=has("VK_ARM_rasterization_order_attachment_access");
        VkPhysicalDeviceRasterizationOrderAttachmentAccessFeaturesEXT order{
            VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_RASTERIZATION_ORDER_ATTACHMENT_ACCESS_FEATURES_EXT};
        VkPhysicalDeviceFeatures2 features{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2};
        if(ext || arm) features.pNext=&order;
        vkGetPhysicalDeviceFeatures2(gpu,&features);
        VkPhysicalDeviceSubgroupProperties sub{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SUBGROUP_PROPERTIES};
        VkPhysicalDeviceProperties2 p{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2,&sub};
        vkGetPhysicalDeviceProperties2(gpu,&p);
        const auto& d=p.properties;
        const auto& l=d.limits;
        std::printf("device=%s vendor=%04x device_id=%08x driver=%08x api=%u.%u.%u\n",
                    d.deviceName,d.vendorID,d.deviceID,d.driverVersion,VK_VERSION_MAJOR(d.apiVersion),
                    VK_VERSION_MINOR(d.apiVersion),VK_VERSION_PATCH(d.apiVersion));
        VkImageFormatProperties image{};
        const auto result=vkGetPhysicalDeviceImageFormatProperties(gpu,VK_FORMAT_R32_UINT,
            VK_IMAGE_TYPE_2D,VK_IMAGE_TILING_OPTIMAL,VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|
            VK_IMAGE_USAGE_INPUT_ATTACHMENT_BIT,0,&image);
        if(result!=VK_ERROR_FORMAT_NOT_SUPPORTED) check(result,"R32_UINT");
        std::printf("r32_color_input=%u max=%ux%u samples=%x color_count=%u input_count=%u set_inputs=%u\n",
                    result==VK_SUCCESS,image.maxExtent.width,image.maxExtent.height,image.sampleCounts,
                    l.maxColorAttachments,l.maxPerStageDescriptorInputAttachments,l.maxDescriptorSetInputAttachments);
        std::printf("roaa_ext=%u roaa_arm=%u color_order=%u interlock=%u feedback_layout=%u shader_int64=%u\n",
                    ext,arm,order.rasterizationOrderColorAttachmentAccess,has("VK_EXT_fragment_shader_interlock"),
                    has("VK_EXT_attachment_feedback_loop_layout"),features.features.shaderInt64);
        std::printf("subpixel_bits=%u interpolation_bits=%u timestamp_ns=%.9f graphics_compute=%u\n",
                    l.subPixelPrecisionBits,l.subPixelInterpolationOffsetBits,l.timestampPeriod,l.timestampComputeAndGraphics);
        std::printf("subgroup=%u stages=%x operations=%x workgroup_max=%u shared_bytes=%u\n",sub.subgroupSize,
                    sub.supportedStages,sub.supportedOperations,l.maxComputeWorkGroupInvocations,l.maxComputeSharedMemorySize);
        vkGetPhysicalDeviceQueueFamilyProperties(gpu,&n,nullptr);
        std::vector<VkQueueFamilyProperties> queues(n);
        vkGetPhysicalDeviceQueueFamilyProperties(gpu,&n,queues.data());
        for(uint32_t i=0;i<n;++i)
            std::printf("family=%u flags=%x queues=%u timestamp_bits=%u\n",
                        i,queues[i].queueFlags,queues[i].queueCount,queues[i].timestampValidBits);
    }
    vkDestroyInstance(instance,nullptr);
}
