// obs-shaderfilter shader: "Matrix" glyphs orbiting the keyed person. Applied
// after a chroma key: the near half of the orbit is drawn over the person, the
// far half only through the keyed-out alpha, so it passes behind the person
// and stays above whatever lies under the source in the scene.

uniform texture2d glyph_atlas<
    string label = "Glyph atlas (matrix-glyphs.png)";
    string widget_type = "file";
>;
uniform int glyph_count<
    string label = "Glyphs";
    string widget_type = "slider";
    int minimum = 1; int maximum = 32; int step = 1;
> = 16;
uniform int trail_length<
    string label = "Trail length";
    string widget_type = "slider";
    int minimum = 0; int maximum = 8; int step = 1;
> = 2;
uniform float center_x<
    string label = "Center X (of width)";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 1.0; float step = 0.005;
> = 0.5;
// Each glyph orbits at its own height between these two
uniform float orbit_top<
    string label = "Highest orbit Y (of height)";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 1.0; float step = 0.005;
> = 0.36;
uniform float orbit_bottom<
    string label = "Lowest orbit Y (of height)";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 1.0; float step = 0.005;
> = 0.9;
uniform float variation<
    string label = "Radius and speed variation";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 0.5; float step = 0.01;
> = 0.2;
uniform float radius_x<
    string label = "Radius X (of height)";
    string widget_type = "slider";
    float minimum = 0.05; float maximum = 1.0; float step = 0.005;
> = 0.63;
uniform float radius_y<
    string label = "Radius Y (of height)";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 0.5; float step = 0.005;
> = 0.065;
uniform float tilt<
    string label = "Tilt (degrees)";
    string widget_type = "slider";
    float minimum = -45.0; float maximum = 45.0; float step = 0.5;
> = -4.0;
uniform float speed<
    string label = "Speed (turns per sec)";
    string widget_type = "slider";
    float minimum = -1.0; float maximum = 1.0; float step = 0.01;
> = 0.12;
uniform float glyph_size<
    string label = "Glyph size (of height)";
    string widget_type = "slider";
    float minimum = 0.01; float maximum = 0.2; float step = 0.001;
> = 0.065;
uniform float trail_spacing<
    string label = "Trail spacing (glyphs)";
    string widget_type = "slider";
    float minimum = 0.5; float maximum = 2.0; float step = 0.05;
> = 0.9;
uniform float change_rate<
    string label = "Symbol changes per sec";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 20.0; float step = 0.1;
> = 3.0;
uniform float glow<
    string label = "Glow";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 1.0; float step = 0.01;
> = 0.5;
uniform float fade_in<
    string label = "Fade in (sec)";
    string widget_type = "slider";
    float minimum = 0.01; float maximum = 2.0; float step = 0.01;
> = 0.3;
uniform float4 glyph_color = {0.35, 1.0, 0.45, 1.0};

// Must match GRID in matrix_atlas.py
#define ATLAS_GRID 8.0

// Small multiplier keeps float32 fractions intact for inputs in the thousands
float hash21(float2 p)
{
    float3 p3 = frac(float3(p.x, p.y, p.x) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return frac((p3.x + p3.y) * p3.z);
}

float4 mainImage(VertData v_in) : TARGET
{
    float2 uv = v_in.uv;
    float2 px = uv * uv_size;
    float h = uv_size.y;
    float ct = cos(radians(tilt));
    float st = sin(radians(tilt));
    // elapsed_time counts from OBS start and loses float32 precision in hours
    float time = elapsed_time_enable;
    float appear = saturate(time / fade_in);

    // Premultiplied layers
    float4 front = float4(0.0, 0.0, 0.0, 0.0);
    float4 back = float4(0.0, 0.0, 0.0, 0.0);

    // Literal bounds: GLSL wants constant loop limits
    for (int i = 0; i < 32; i++) {
        if (i >= glyph_count)
            break;
        float fi = float(i);
        // Golden ratio steps spread heights evenly for any count and put
        // glyphs that are neighbours in phase on distant orbits
        float level = frac(fi * 0.618034 + 0.3);
        float2 center = float2(center_x * uv_size.x, lerp(orbit_top, orbit_bottom, level) * h);
        float rx = radius_x * (1.0 + (hash21(float2(fi, 7.7)) - 0.5) * 2.0 * variation);
        float spin = speed * (1.0 + (hash21(float2(fi, 9.3)) - 0.5) * 2.0 * variation);
        float phase = 6.28318 * (fi / float(glyph_count) + hash21(float2(fi, 2.2)) * 0.3);
        float turn = time * spin * 6.28318 + phase;
        // Trail glyphs sit one glyph apart along the front of the ring
        float trail_step = trail_spacing * glyph_size / rx * sign(speed);
        for (int j = 0; j < 9; j++) {
            if (j > trail_length)
                break;
            float fj = float(j);
            float a = turn - fj * trail_step;
            // +1 is the point nearest to the camera, seen slightly from above
            float depth = sin(a);
            float2 off = float2(cos(a) * rx, depth * radius_y) * h;
            off = float2(off.x * ct - off.y * st, off.x * st + off.y * ct);
            float closeness = depth * 0.5 + 0.5;
            float size = glyph_size * h * lerp(0.65, 1.0, closeness);
            float2 local = (px - center - off) / size + 0.5;
            // Halo reaches half a glyph past the cell
            if (local.x < -0.5 || local.x > 1.5 || local.y < -0.5 || local.y > 1.5)
                continue;

            float slot = fi * 9.0 + fj;
            float tick = floor(time * change_rate + hash21(float2(slot, 1.3)) * 10.0);
            float idx = floor(hash21(float2(slot, tick)) * ATLAS_GRID * ATLAS_GRID);
            float2 cell = float2(idx - floor(idx / ATLAS_GRID) * ATLAS_GRID, floor(idx / ATLAS_GRID));

            float mask = 0.0;
            if (local.x >= 0.0 && local.x <= 1.0 && local.y >= 0.0 && local.y <= 1.0)
                mask = glyph_atlas.Sample(textureSampler, (cell + local) / ATLAS_GRID).r;
            float2 d = local - 0.5;
            float halo = exp(-dot(d, d) * 10.0) * glow * 0.35;

            float light = lerp(0.35, 1.0, closeness) * (1.0 - fj / float(trail_length + 1)) * appear;
            // The leading glyph is near white, as in the code rain
            float3 col = lerp(glyph_color.rgb, float3(1.0, 1.0, 1.0), j == 0 ? 0.6 : 0.0);
            float ga = saturate(mask + halo * (1.0 - mask)) * light;
            float4 g = float4(col * ga, ga);
            if (depth >= 0.0)
                front += g * (1.0 - front.a);
            else
                back += g * (1.0 - back.a);
        }
    }

    float4 cam = image.Sample(textureSampler, uv);
    float3 rgb = cam.rgb * cam.a + back.rgb * (1.0 - cam.a);
    float alpha = cam.a + back.a * (1.0 - cam.a);
    rgb = front.rgb + rgb * (1.0 - front.a);
    alpha = front.a + alpha * (1.0 - front.a);
    return float4(rgb / max(alpha, 0.0001), alpha);
}
