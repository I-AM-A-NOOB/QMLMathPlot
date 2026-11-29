#version 440
@INCLUDE:common/uniforms.glsl@

layout(location = 0) in vec2 a;
layout(location = 1) in vec2 b;
layout(location = 2) in float side;
layout(location = 3) in float atEnd;
layout(location = 4) in vec2 local;

layout(location = 0) out vec4 vColor;
layout(location = 1) out vec2 vLocal;

vec2 toScreen(vec2 p) {
    return vec2((p.x - camera.x) / camera.z + size.x * 0.5,
                (camera.y - p.y) / camera.w + size.y * 0.5);
}

void main() {
    vec2 p0 = toScreen(a);
    vec2 pos;
    if (local.x != 0.0 || local.y != 0.0) {
        // Join/cap disc: expand the centre by the screen-space radius.
        pos = p0 + local * (lineWidth * 0.5);
    } else {
        vec2 p1 = toScreen(b);
        vec2 delta = p1 - p0;
        float length_px = length(delta);
        vec2 normal = length_px > 1e-6
            ? vec2(-delta.y, delta.x) / length_px * (lineWidth * 0.5) : vec2(0.0);
        pos = mix(p0, p1, atEnd) + normal * side;
    }
    gl_Position = vec4(pos.x / size.x * 2.0 - 1.0,
                       1.0 - pos.y / size.y * 2.0, 0.0, 1.0);
    vColor = vec4(color.rgb * color.a, color.a);
    vLocal = local;
}
