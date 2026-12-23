#version 450
layout(location=0) flat in uint primitive;
layout(location=0) out uint colorWord;
layout(location=1) out uint depthWord;
layout(push_constant) uniform Params { uint reverseOrder; };
#ifdef CONSUMER
layout(input_attachment_index=0,binding=0) uniform usubpassInput colorIn;
layout(input_attachment_index=1,binding=1) uniform usubpassInput depthIn;
#endif
void main() {
    uint x=uint(gl_FragCoord.x),y=uint(gl_FragCoord.y);
#ifndef CONSUMER
    colorWord=(primitive^reverseOrder)==0u?0x80112233u:0x90445566u;
    depthWord=(y<2u?0x80000000u:0xa5800000u)+(primitive^reverseOrder);
#else
    uint prior=subpassLoad(depthIn).r;
    uint mask=y<2u?0xffffffffu:0xffffffu;
    uint z=(prior&mask)+x%3u-1u;
    uint alpha=104u+x/3u;
    bool pass=(y%2u==0u?z>=(prior&mask):z>(prior&mask)) && alpha>=105u;
    uint c=subpassLoad(colorIn).r;
    colorWord=pass?(c&0x00ff00ffu)|(alpha<<24u)|0x0000fe00u:c;
    depthWord=pass?(prior&~mask)|z:prior;
#endif
}
