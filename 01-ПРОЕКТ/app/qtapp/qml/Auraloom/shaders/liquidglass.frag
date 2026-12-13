#version 310 es
// Liquid Glass material for Auraloom (Qt Quick / ShaderEffect, Vulkan-style GLSL).
//
// One pass per surface over ONE shared scene capture:
//   sharp backdrop  -> bounded Snell edge refraction, chromatic dispersion,
//                      fine detail and text visibility under the glass;
//   frost backdrop  -> a second, pre-blurred branch derived from the SAME
//                      capture (GlassBackdropSource), shared by all surfaces;
//   matte mix       -> material = mix(refractedSharp, frosted, frostAmount),
//                      followed by the existing background-aware tint,
//                      specular sheen, light edge, dark rim and depth shadow.
// No full-screen blur and no blur kernel per panel.
//
// The SDF bevel + bounded Snell displacement model is adapted from the
// Auraloom Liquid Glass Lab V2 prototype, which ports smirki/glasswork (MIT).
// See Documentation/LEGAL/THIRD_PARTY_NOTICES.md for attribution and licence.
//
// This source is NOT loaded directly: compile it to liquidglass.frag.qsb with
//   pyside6-qsb --glsl "310 es" --hlsl 50 --msl 12 -o liquidglass.frag.qsb liquidglass.frag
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
    float blurScale;       // legacy: scales the frost branch (0 = sharp only)
    float shadowStrength;
    float frostAmount;     // 0 = sharp backdrop, 1 = fully frosted backdrop
    float refractiveIndex;
    float dispersion;      // chromatic split of the refracted sharp sample
    float rimWidth;        // light-edge falloff width in px
    float keyLight;
    float ambientLight;
    float saturation;
    float bevelWidth;      // width of the refracting bevel in px
} ubuf;

layout(binding = 1) uniform sampler2D backdrop;
layout(binding = 2) uniform sampler2D frostBackdrop;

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

// ShaderEffectSource textures arrive vertically mirrored relative to the
// item coordinate system (item Y grows down, texture V grows up). Without
// this flip the glass shows the scene upside down: measured with a unique
// coordinate-tile palette - the probe at y=762 sampled scene row 0 (y~138)
// while X mapped correctly.
vec2 backdropUV(vec2 px) {
    vec2 uv = (ubuf.backdropOrigin + px) / max(ubuf.backdropSize, vec2(1.0));
    uv.y = 1.0 - uv.y;
    return clamp(uv, vec2(0.002), vec2(0.998));
}

vec3 sampleScene(vec2 px) {
    return texture(backdrop, backdropUV(px)).rgb;
}

vec3 sampleFrost(vec2 px) {
    return texture(frostBackdrop, backdropUV(px)).rgb;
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

    // --- bevel normal + bounded Snell displacement (edge-only lensing) ---
    vec2 nrm = sdfNormal(pc, halfSize, ubuf.radius);
    float depth = clamp(-d / max(ubuf.bevelWidth, 0.001), 0.0, 1.0);
    // depth = 1 on the flat face, 0 at the outer rim.
    vec3 normal = normalize(vec3(nrm * sqrt(max(1.0 - depth * depth, 0.0)),
                                depth));
    vec3 incident = vec3(0.0, 0.0, -1.0);
    vec3 bent = refract(incident, normal, 1.0 / max(ubuf.refractiveIndex, 1.001));

    float strength = clamp(ubuf.refraction, 0.0, 1.5);
    vec2 offset = bent.xy * ubuf.bevelWidth * strength * (1.0 - depth);
    offset *= (1.0 - ubuf.pressed * 0.6);
    float maxTravel = max(ubuf.bevelWidth * 1.20, 1.0);
    float travel = length(offset);
    if (travel > maxTravel)
        offset *= maxTravel / travel;

    // --- sharp backdrop: refraction first, then chromatic dispersion ---
    vec3 sharp = sampleScene(p + offset);
    if (ubuf.quality > 0.5 && ubuf.dispersion > 0.0 && travel > 0.05) {
        float chroma = ubuf.dispersion * travel;
        vec2 spread = offset / max(travel, 0.0001) * min(chroma, 1.5);
        if (length(spread) > 0.2) {
            sharp.r = sampleScene(p + offset + spread).r;
            sharp.b = sampleScene(p + offset - spread).b;
        }
    }

    // --- frost branch: same coordinates, same offset, no per-panel blur ---
    vec3 frosted = sampleFrost(p + offset);
    // blurScale is the legacy lab slider: 1 = the surface's frostAmount,
    // 0 = sharp only. Motion mode never raises the matte amount.
    float frost = clamp(ubuf.frostAmount * clamp(ubuf.blurScale, 0.0, 1.0),
                        0.0, 0.55);
    vec3 scene = mix(sharp, frosted, frost);

    // --- tint respects the background luminance ---
    float lum = dot(scene, vec3(0.299, 0.587, 0.114));
    float tintAmt = ubuf.tintStrength * mix(1.0, 0.55, smoothstep(0.02, 0.45, lum));
    vec3 col = mix(scene, ubuf.tint.rgb, tintAmt);
    col = mix(vec3(dot(col, vec3(0.299, 0.587, 0.114))), col,
              clamp(ubuf.saturation, 0.0, 1.8));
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
                   + pointerGlow * 0.55 * ubuf.hover)
                  * ubuf.specular * ubuf.keyLight;
    col += vec3(0.90, 0.94, 1.0) * sheen * inside;

    // pressed: inner top shade
    float innerTop = exp(-max(0.0, p.y) / max(4.0, surface.y * 0.10)) * ubuf.pressed;
    col *= 1.0 - innerTop * 0.18;

    // --- edge light: thin, directional, no neon frame ---
    float rim = exp(-max(0.0, -d) * (1.5 / max(ubuf.rimWidth, 0.05)));
    float dir = 0.30 + 0.70 * clamp(dot(nrm, normalize(vec2(-0.45, -0.89))), 0.0, 1.0);
    col += vec3(0.92, 0.95, 1.0) * rim * dir * ubuf.edgeLight * ubuf.keyLight
           * (0.55 + 0.45 * ubuf.hover) * inside;
    // ambient fill: keeps the material readable on very dark backdrops
    col += vec3(0.82, 0.88, 1.0) * rim * ubuf.ambientLight * 0.10 * inside;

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
