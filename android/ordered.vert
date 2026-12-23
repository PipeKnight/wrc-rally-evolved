#version 450
layout(location=0) flat out uint primitive;
void main() {
    const vec2 p[3]=vec2[](vec2(-1,-1),vec2(3,-1),vec2(-1,3));
    gl_Position=vec4(p[gl_VertexIndex%3],0,1);
    primitive=uint(gl_VertexIndex)/3u;
}
