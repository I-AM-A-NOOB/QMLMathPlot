// GGB-style polygon offset for the wireframe: pull the line slightly toward the camera in
// clip space instead of moving vertices along the surface normal.
void MAIN() {
    vec4 clip = MODELVIEWPROJECTION_MATRIX * vec4(VERTEX, 1.0);
    clip.z -= depthBias * clip.w;
    POSITION = clip;
}
