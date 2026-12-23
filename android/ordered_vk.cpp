// Standalone Android experiment: ordered R32_UINT color and depth transfer
// across a real subpass dependency. No interlock or same-draw feedback.
#include <vulkan/vulkan.h>
#include <cstdio>
#include <cstdlib>
#include <vector>

using U=uint32_t;
constexpr U W=9,H=4,N=W*H;
static constexpr U vertex[]=
#include "vertex.inc"
;
static constexpr U produce[]=
#include "produce.inc"
;
static constexpr U consume[]=
#include "consume.inc"
;
#define VK(call) do { VkResult r=(call); if(r!=VK_SUCCESS){ \
    std::fprintf(stderr,"%s: %d\n",#call,r); std::exit(2); } }while(false)

int main(){
    VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
    app.apiVersion=VK_API_VERSION_1_1;
    VkInstanceCreateInfo ci{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
    ci.pApplicationInfo=&app;
    VkInstance instance{};
    VK(vkCreateInstance(&ci,nullptr,&instance));
    U count=0;
    VK(vkEnumeratePhysicalDevices(instance,&count,nullptr));
    if(!count) return 3;
    std::vector<VkPhysicalDevice> adapters(count);
    VK(vkEnumeratePhysicalDevices(instance,&count,adapters.data()));
    const auto gpu=adapters.front();
    VkPhysicalDeviceProperties props{};
    vkGetPhysicalDeviceProperties(gpu,&props);
    vkGetPhysicalDeviceQueueFamilyProperties(gpu,&count,nullptr);
    std::vector<VkQueueFamilyProperties> families(count);
    vkGetPhysicalDeviceQueueFamilyProperties(gpu,&count,families.data());
    U family=0;
    while(family<count && !(families[family].queueFlags&VK_QUEUE_GRAPHICS_BIT)) ++family;
    if(family==count) return 4;
    float priority=1;
    VkDeviceQueueCreateInfo qci{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
    qci.queueFamilyIndex=family; qci.queueCount=1; qci.pQueuePriorities=&priority;
    VkDeviceCreateInfo dc{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
    dc.queueCreateInfoCount=1; dc.pQueueCreateInfos=&qci;
    VkDevice dev{};
    VK(vkCreateDevice(gpu,&dc,nullptr,&dev));
    VkQueue queue{};
    vkGetDeviceQueue(dev,family,0,&queue);
    VkPhysicalDeviceMemoryProperties mem{};
    vkGetPhysicalDeviceMemoryProperties(gpu,&mem);
    auto allocate=[&](VkMemoryRequirements req,U flags){
        VkMemoryAllocateInfo a{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
        a.allocationSize=req.size;
        U i=0;
        while(i<mem.memoryTypeCount && (!(req.memoryTypeBits&(1u<<i)) ||
                (mem.memoryTypes[i].propertyFlags&flags)!=flags)) ++i;
        if(i==mem.memoryTypeCount) std::exit(5);
        a.memoryTypeIndex=i;
        VkDeviceMemory m{};
        VK(vkAllocateMemory(dev,&a,nullptr,&m));
        return m;
    };
    VkBufferCreateInfo bc{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
    bc.size=4*N*sizeof(U); bc.usage=VK_BUFFER_USAGE_TRANSFER_DST_BIT;
    VkBuffer buf{};
    VK(vkCreateBuffer(dev,&bc,nullptr,&buf));
    VkMemoryRequirements req{};
    vkGetBufferMemoryRequirements(dev,buf,&req);
    auto dst=allocate(req,VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
    VK(vkBindBufferMemory(dev,buf,dst,0));
    VkImage images[4]{};
    VkImageView views[4]{};
    VkDeviceMemory blocks[4]{};
    VkAttachmentDescription desc[4]{};
    VkAttachmentReference write[4]{},read[2]{};
    for(U i=0;i<4;++i){
        VkImageCreateInfo im{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};
        im.imageType=VK_IMAGE_TYPE_2D; im.format=VK_FORMAT_R32_UINT;
        im.extent={W,H,1}; im.mipLevels=im.arrayLayers=1; im.samples=VK_SAMPLE_COUNT_1_BIT;
        im.usage=VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_INPUT_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
        VK(vkCreateImage(dev,&im,nullptr,images+i));
        vkGetImageMemoryRequirements(dev,images[i],&req);
        blocks[i]=allocate(req,VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
        VK(vkBindImageMemory(dev,images[i],blocks[i],0));
        VkImageViewCreateInfo v{VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO};
        v.image=images[i]; v.viewType=VK_IMAGE_VIEW_TYPE_2D; v.format=im.format;
        v.subresourceRange={VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1};
        VK(vkCreateImageView(dev,&v,nullptr,views+i));
        desc[i]={0,im.format,im.samples,VK_ATTACHMENT_LOAD_OP_DONT_CARE,VK_ATTACHMENT_STORE_OP_STORE,
                 VK_ATTACHMENT_LOAD_OP_DONT_CARE,VK_ATTACHMENT_STORE_OP_DONT_CARE,
                 VK_IMAGE_LAYOUT_UNDEFINED,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL};
        write[i]={i,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
        if(i<2) read[i]={i,VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL};
    }
    VkSubpassDescription sub[2]{};
    for(U i=0;i<2;++i){
        sub[i].colorAttachmentCount=2; sub[i].pColorAttachments=write+2*i;
    }
    sub[1].inputAttachmentCount=2; sub[1].pInputAttachments=read;
    VkSubpassDependency deps[]{
        {0,1,VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT,
         VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT,VK_ACCESS_INPUT_ATTACHMENT_READ_BIT,VK_DEPENDENCY_BY_REGION_BIT},
        {1,VK_SUBPASS_EXTERNAL,VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT|VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT,
         VK_PIPELINE_STAGE_TRANSFER_BIT,VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT|VK_ACCESS_INPUT_ATTACHMENT_READ_BIT,VK_ACCESS_TRANSFER_READ_BIT,0}};
    VkRenderPassCreateInfo rc{VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO};
    rc.attachmentCount=4; rc.pAttachments=desc; rc.subpassCount=2; rc.pSubpasses=sub;
    rc.dependencyCount=2; rc.pDependencies=deps;
    VkRenderPass pass{};
    VK(vkCreateRenderPass(dev,&rc,nullptr,&pass));
    VkFramebufferCreateInfo fc{VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO};
    fc.renderPass=pass; fc.attachmentCount=4; fc.pAttachments=views;
    fc.width=W; fc.height=H; fc.layers=1;
    VkFramebuffer fb{};
    VK(vkCreateFramebuffer(dev,&fc,nullptr,&fb));
    VkDescriptorSetLayoutBinding bindings[2]{};
    for(U i=0;i<2;++i) bindings[i]={i,VK_DESCRIPTOR_TYPE_INPUT_ATTACHMENT,1,VK_SHADER_STAGE_FRAGMENT_BIT,nullptr};
    VkDescriptorSetLayoutCreateInfo sc{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
    sc.bindingCount=2; sc.pBindings=bindings;
    VkDescriptorSetLayout layout{};
    VK(vkCreateDescriptorSetLayout(dev,&sc,nullptr,&layout));
    VkDescriptorPoolSize ps{VK_DESCRIPTOR_TYPE_INPUT_ATTACHMENT,2};
    VkDescriptorPoolCreateInfo pc{VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO};
    pc.maxSets=1; pc.poolSizeCount=1; pc.pPoolSizes=&ps;
    VkDescriptorPool pool{};
    VK(vkCreateDescriptorPool(dev,&pc,nullptr,&pool));
    VkDescriptorSetAllocateInfo alloc{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
    alloc.descriptorPool=pool; alloc.descriptorSetCount=1; alloc.pSetLayouts=&layout;
    VkDescriptorSet set{};
    VK(vkAllocateDescriptorSets(dev,&alloc,&set));
    for(U i=0;i<2;++i){
        VkDescriptorImageInfo image{nullptr,views[i],read[i].layout};
        VkWriteDescriptorSet d{VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET};
        d.dstSet=set; d.dstBinding=i; d.descriptorCount=1;
        d.descriptorType=ps.type; d.pImageInfo=&image;
        vkUpdateDescriptorSets(dev,1,&d,0,nullptr);
    }
    VkPushConstantRange range{VK_SHADER_STAGE_FRAGMENT_BIT,0,4};
    VkPipelineLayoutCreateInfo lc{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    lc.setLayoutCount=1; lc.pSetLayouts=&layout;
    lc.pushConstantRangeCount=1; lc.pPushConstantRanges=&range;
    VkPipelineLayout pl{};
    VK(vkCreatePipelineLayout(dev,&lc,nullptr,&pl));
    auto shader=[&](auto& code){
        VkShaderModuleCreateInfo s{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};
        s.pCode=code; s.codeSize=sizeof code;
        VkShaderModule mod{};
        VK(vkCreateShaderModule(dev,&s,nullptr,&mod));
        return mod;
    };
    VkShaderModule shaders[]={shader(vertex),shader(produce),shader(consume)};
    VkPipelineVertexInputStateCreateInfo vi{VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};
    VkPipelineInputAssemblyStateCreateInfo ia{VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO};
    ia.topology=VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST;
    VkViewport vp{0,0,float(W),float(H),0,1};
    VkRect2D rect{{0,0},{W,H}};
    VkPipelineViewportStateCreateInfo vs{VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO};
    vs.viewportCount=vs.scissorCount=1; vs.pViewports=&vp; vs.pScissors=&rect;
    VkPipelineRasterizationStateCreateInfo rs{VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO};
    rs.lineWidth=1;
    VkPipelineMultisampleStateCreateInfo ms{VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO};
    ms.rasterizationSamples=VK_SAMPLE_COUNT_1_BIT;
    VkPipelineColorBlendAttachmentState blends[2]{};
    for(auto& b:blends) b.colorWriteMask=VK_COLOR_COMPONENT_R_BIT;
    VkPipelineColorBlendStateCreateInfo bs{VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO};
    bs.attachmentCount=2; bs.pAttachments=blends;
    VkPipeline pipe[2]{};
    for(U i=0;i<2;++i){
        VkPipelineShaderStageCreateInfo stages[]={
            {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,nullptr,0,VK_SHADER_STAGE_VERTEX_BIT,shaders[0],"main"},
            {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,nullptr,0,VK_SHADER_STAGE_FRAGMENT_BIT,shaders[1+i],"main"}};
        VkGraphicsPipelineCreateInfo p{VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO};
        p.stageCount=2; p.pStages=stages; p.pVertexInputState=&vi; p.pInputAssemblyState=&ia;
        p.pViewportState=&vs; p.pRasterizationState=&rs; p.pMultisampleState=&ms; p.pColorBlendState=&bs;
        p.layout=pl; p.renderPass=pass; p.subpass=i;
        VK(vkCreateGraphicsPipelines(dev,nullptr,1,&p,nullptr,pipe+i));
    }
    VkCommandPoolCreateInfo cc{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
    cc.queueFamilyIndex=family;
    VkCommandPool cp{};
    VK(vkCreateCommandPool(dev,&cc,nullptr,&cp));
    VkCommandBufferAllocateInfo ca{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
    ca.commandPool=cp; ca.commandBufferCount=1;
    VkCommandBuffer cmd{};
    VK(vkAllocateCommandBuffers(dev,&ca,&cmd));
    U errors=0;
    for(U run=0;run<4;++run){
        const U reverse=run&1;
        VK(vkResetCommandPool(dev,cp,0));
        VkCommandBufferBeginInfo begin{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
        VK(vkBeginCommandBuffer(cmd,&begin));
        VkRenderPassBeginInfo render{VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO};
        render.renderPass=pass; render.framebuffer=fb; render.renderArea=rect;
        vkCmdBeginRenderPass(cmd,&render,VK_SUBPASS_CONTENTS_INLINE);
        vkCmdBindPipeline(cmd,VK_PIPELINE_BIND_POINT_GRAPHICS,pipe[0]);
        vkCmdPushConstants(cmd,pl,range.stageFlags,0,4,&reverse);
        if(run<2) vkCmdDraw(cmd,6,1,0,0);
        else { vkCmdDraw(cmd,3,1,0,0); vkCmdDraw(cmd,3,1,3,0); }
        vkCmdNextSubpass(cmd,VK_SUBPASS_CONTENTS_INLINE);
        vkCmdBindPipeline(cmd,VK_PIPELINE_BIND_POINT_GRAPHICS,pipe[1]);
        vkCmdBindDescriptorSets(cmd,VK_PIPELINE_BIND_POINT_GRAPHICS,pl,0,1,&set,0,nullptr);
        vkCmdDraw(cmd,3,1,0,0);
        vkCmdEndRenderPass(cmd);
        for(U i=0;i<4;++i){
            VkBufferImageCopy copy{};
            copy.bufferOffset=i*N*sizeof(U);
            copy.imageSubresource={VK_IMAGE_ASPECT_COLOR_BIT,0,0,1};
            copy.imageExtent={W,H,1};
            vkCmdCopyImageToBuffer(cmd,images[i],VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,buf,1,&copy);
        }
        VkMemoryBarrier host{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
        host.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT; host.dstAccessMask=VK_ACCESS_HOST_READ_BIT;
        vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_HOST_BIT,0,1,&host,0,nullptr,0,nullptr);
        VK(vkEndCommandBuffer(cmd));
        VkSubmitInfo submit{VK_STRUCTURE_TYPE_SUBMIT_INFO};
        submit.commandBufferCount=1; submit.pCommandBuffers=&cmd;
        VK(vkQueueSubmit(queue,1,&submit,nullptr));
        VK(vkQueueWaitIdle(queue));
        void* mapped{};
        VK(vkMapMemory(dev,dst,0,bc.size,0,&mapped));
        for(U i=0;i<N;++i){
            const U x=i%W,y=i/W;
            const U c=reverse?0x80112233:0x90445566,z=(y<2?0x80000000:0xa5800000)+(1-reverse);
            const bool replace=x>=3 && (x%3==2 || (x%3==1 && y%2==0));
            const U words[]={c,z,replace?((104+x/3)<<24)|0xfe00|(c&0xff00ff):c,replace?z+x%3-1:z};
            for(U j=0;j<4;++j) errors+=static_cast<const U*>(mapped)[j*N+i]!=words[j];
        }
        vkUnmapMemory(dev,dst);
    }
    std::printf("device=%s driver=%08x extensions=0 subpasses=2 draws=single,split orders=2 words=%u errors=%u\n",
                props.deviceName,props.driverVersion,16*N,errors);
    vkDestroyCommandPool(dev,cp,nullptr);
    for(auto p:pipe) vkDestroyPipeline(dev,p,nullptr);
    for(auto s:shaders) vkDestroyShaderModule(dev,s,nullptr);
    vkDestroyPipelineLayout(dev,pl,nullptr);
    vkDestroyDescriptorPool(dev,pool,nullptr);
    vkDestroyDescriptorSetLayout(dev,layout,nullptr);
    vkDestroyFramebuffer(dev,fb,nullptr);
    vkDestroyRenderPass(dev,pass,nullptr);
    for(U i=0;i<4;++i){
        vkDestroyImageView(dev,views[i],nullptr);
        vkDestroyImage(dev,images[i],nullptr);
        vkFreeMemory(dev,blocks[i],nullptr);
    }
    vkDestroyBuffer(dev,buf,nullptr);
    vkFreeMemory(dev,dst,nullptr);
    vkDestroyDevice(dev,nullptr);
    vkDestroyInstance(instance,nullptr);
    return errors?6:0;
}
