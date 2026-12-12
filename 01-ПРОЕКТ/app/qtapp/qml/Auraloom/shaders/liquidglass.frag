#version 310 es
// Liquid Glass material for Auraloom (Qt Quick / ShaderEffect, Vulkan-style GLSL).
// One pass per surface: local blur of the shared scene capture, background-aware
// tint, thin directional edge light, soft specular sheen, darkened rim, depth
// shadow and very moderate edge-only refraction. No full-screen blur per panel.
//
// This source is NOT loaded directly: compile it to liquidglass.frag.qsb with
//   qsb --glsl "310 es" --hlsl 50 --msl 12 -o liquidglass.frag.qsb liquidglass.frag
// (runtime shader baking for ShaderEffect fails silently in this environment;
// the precompiled .qsb works on D3D11).

precision highp float;

layout(location = 0) in highp vec2 qt_TexCoord0;
layout(location = 0) out lowp vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 backdropOrigin;   // top-left of the surface in capture coordinates
    vec2 backdropSize;     // size of the captured content item
    vec2 surfaceSize;      // glass surface size (without shadow margin)
    vec2 pointer;          // hover point in surface coordinates
    float margin;          // shadow margin around the surface
    float radius;
    vec4 tint;
    float tintStrength;
    float edgeLight;
    float specular;
    float refraction;
    float hover;
    float pressed;
    float focusRing;
    float quality;         // 1 full, 0.7 balanced, 0.35 reduced
    float blurScale;
    float shadowStrength;
} ubuf;

layout(binding = 1) uniform sampler2D backdrop;

float sdRoundRect(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + r;
    return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r;
}

vec2 sdfNormal(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + r;
    vec2 g;
    if (q.x > 0.0 && q.y > 0.0)
        g = normalize(q);
    else if (q.x > q.y)
        g = vec2(1.0, 0.0);
    else
        g = vec2(0.0, 1.0);
    return normalize(sign(p) * g);
}

vec3 sampleScene(vec2 px) {
    vec2 uv = (ubuf.backdropOrigin + px) / max(ubuf.backdropSize, vec2(1.0));
    return texture(backdrop, clamp(uv, vec2(0.002), vec2(0.998))).rgb;
}

// 13 taps: centre + two rings. Runs only inside the surface rectangle.
vec3 blurScene(vec2 px, float spread) {
    vec3 acc = sampleScene(px) * 0.16;
    for (int i = 0; i < 6; i++) {
        float a = float(i) * 1.0471976;
        vec2 dir = vec2(cos(a), sin(a));
        acc += sampleScene(px + dir * spread * 0.55) * 0.10;
        acc += sampleScene(px + dir * spread) * 0.06;
    }
    return acc / 1.12;
}

void main() {
    float m = ubuf.margin;
    vec2 surface = ubuf.surfaceSize;
    vec2 p = qt_TexCoord0 * (surface + vec2(2.0 * m)) - vec2(m);
    vec2 halfSize = surface * 0.5;
    vec2 pc = p - halfSize;

    float d = sdRoundRect(pc, halfSize, ubuf.radius);
    float inside = 1.0 - smoothstep(-0.7, 0.7, d);

    // --- depth: soft shadow under the surface ---
    float ds = sdRoundRect(pc - vec2(0.0, 6.0), halfSize, ubuf.radius);
    float shadow = 1.0 - smoothstep(-2.0, ubuf.radius + 22.0, ds);
    shadow *= (1.0 - inside) * ubuf.shadowStrength * 0.6;

    // --- backdrop: local blur + edge-only refraction ---
    vec2 nrm = sdfNormal(pc, halfSize, ubuf.radius);
    float edgeFactor = exp(-max(0.0, -d) / max(2.0, ubuf.radius * 0.45));
    vec2 offset = nrm * ubuf.refraction * edgeFactor * (1.0 - ubuf.pressed * 0.6);
    float spread = mix(5.0, 12.0, ubuf.quality) * ubuf.blurScale;
    vec3 scene = blurScene(p + offset, spread);

    // chromatic fringe only at the rim and only in the higher quality tiers
    if (ubuf.quality > 0.5 && ubuf.refraction > 0.5) {
        float fringe = edgeFactor * 0.45;
        scene.r = mix(scene.r, sampleScene(p + offset * 1.3).r, fringe);
        scene.b = mix(scene.b, sampleScene(p + offset * 0.7).b, fringe);
    }

    // --- tint respects the background luminance ---
    float lum = dot(scene, vec3(0.299, 0.587, 0.114));
    float tintAmt = ubuf.tintStrength * mix(1.0, 0.55, smoothstep(0.02, 0.45, lum));
    vec3 col = mix(scene, ubuf.tint.rgb, tintAmt);
    col = mix(vec3(dot(col, vec3(0.299, 0.587, 0.114))), col, 1.05);
    col *= 1.0 + 0.05 * ubuf.hover - 0.06 * ubuf.pressed;

    // --- specular: soft top band + pointer response ---
    float topSheen = clamp(1.0 - p.y / max(surface.y, 1.0), 0.0, 1.0);
    float bandY = surface.y * (0.16 + 0.05 * ubuf.pressed)
                  + (p.x / max(surface.x, 1.0) - 0.5) * surface.y * 0.14;
    float tb = (p.y - bandY) / max(12.0, surface.y * 0.20);
    float band = exp(-tb * tb);
    float tp = length(p - ubuf.pointer) / max(26.0, max(surface.x, surface.y) * 0.38);
    float pointerGlow = exp(-tp * tp);
    float sheen = (band * 0.5 + topSheen * topSheen * 0.22
                   + pointerGlow * 0.55 * ubuf.hover) * ubuf.specular;
    col += vec3(0.90, 0.94, 1.0) * sheen * inside;

    // pressed: inner top shade
    float innerTop = exp(-max(0.0, p.y) / max(4.0, surface.y * 0.10)) * ubuf.pressed;
    col *= 1.0 - innerTop * 0.18;

    // --- edge light: thin, directional, no neon frame ---
    float rim = exp(-max(0.0, -d) * 1.5);
    float dir = 0.30 + 0.70 * clamp(dot(nrm, normalize(vec2(-0.45, -0.89))), 0.0, 1.0);
    col += vec3(0.92, 0.95, 1.0) * rim * dir * ubuf.edgeLight
           * (0.55 + 0.45 * ubuf.hover) * inside;

    // --- darkened rim: the lower edge goes darker than the background ---
    float darkRim = exp(-max(0.0, -d) * 2.2) * clamp(-nrm.y, 0.0, 1.0);
    col *= 1.0 - darkRim * 0.30 * inside;

    // --- focus: thin accent ring just inside the edge ---
    float tr = (max(0.0, -d) - 2.4) / 1.1;
    float ring = exp(-tr * tr) * ubuf.focusRing;
    col = mix(col, vec3(0.36, 0.46, 0.98), ring * 0.9);

    // --- compose: glass is opaque (it already contains the backdrop),
    //     the shadow around it is semi-transparent (premultiplied output) ---
    float alpha = inside + shadow * (1.0 - inside);
    vec3 straight = mix(vec3(0.008, 0.012, 0.03), col, inside);
    fragColor = vec4(straight * alpha, alpha) * ubuf.qt_Opacity;
}
