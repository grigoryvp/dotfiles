// obs-shaderfilter shader: horizontal bands of compression artifacts
// (macroblocks, DCT ringing, broken motion vectors, chroma bleed) that break
// through in short irregular tics, like a nervous twitch.
// Applied after a chroma key, so alpha travels with the displaced pixels.

uniform float intensity<
    string label = "Intensity";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 1.0; float step = 0.01;
> = 0.7;
uniform float tic_length<
    string label = "Tic length (sec)";
    string widget_type = "slider";
    float minimum = 0.02; float maximum = 1.0; float step = 0.01;
> = 0.15;
uniform float tic_pause<
    string label = "Average pause (sec)";
    string widget_type = "slider";
    float minimum = 0.05; float maximum = 3.0; float step = 0.05;
> = 0.6;
uniform float tic_chance<
    string label = "Tic chance";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 1.0; float step = 0.01;
> = 0.75;
uniform float band_count<
    string label = "Band count";
    string widget_type = "slider";
    float minimum = 2.0; float maximum = 80.0; float step = 1.0;
> = 24.0;
uniform float band_density<
    string label = "Band density";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 1.0; float step = 0.01;
> = 0.3;
uniform float block_size<
    string label = "Macroblock size (px)";
    string widget_type = "slider";
    float minimum = 4.0; float maximum = 64.0; float step = 1.0;
> = 16.0;
uniform float max_shift<
    string label = "Max band shift";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 0.5; float step = 0.005;
> = 0.08;
uniform float glitch_fps<
    string label = "Glitch FPS";
    string widget_type = "slider";
    float minimum = 1.0; float maximum = 60.0; float step = 1.0;
> = 15.0;
uniform float4 tint_color = {1.0, 0.15, 0.1, 1.0};
uniform float tint_amount<
    string label = "Tint amount";
    string widget_type = "slider";
    float minimum = 0.0; float maximum = 1.0; float step = 0.01;
> = 0.0;

// sin-free hash: stable across GPUs after HLSL->GLSL translation.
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
    float4 clean = image.Sample(textureSampler, uv);

    // elapsed_time counts from OBS start; wrapped so hashes keep precision
    float time = fmod(elapsed_time, 600.0);
    // Stepped time gives the choppy "decoder hiccup" feel.
    float t = floor(time * glitch_fps);

    // Tics are scheduled from the key press, so the first one fires at once.
    // The seed is the press moment: each hold gets its own rhythm.
    float hold = elapsed_time_enable;
    float seed = floor(fmod(elapsed_time - hold, 600.0));
    float cycle = tic_length + tic_pause;
    float tic = floor(hold / cycle);
    float in_cycle = hold - tic * cycle;
    float len = min(tic_length * lerp(0.5, 1.5, hash21(float2(tic, seed + 1.1))), cycle);
    // Random onset within the cycle makes pauses uneven, and skipped cycles
    // give an occasional longer calm
    float start = tic < 0.5 ? 0.0 : hash21(float2(tic, seed + 2.3)) * (cycle - len);
    float fired = tic < 0.5 ? 1.0 : step(hash21(float2(tic, seed + 3.7)), tic_chance);
    float burst = fired * step(start, in_cycle) * step(in_cycle, start + len);
    float amp = intensity * lerp(0.6, 1.0, hash21(float2(tic, seed + 4.9)));

    // Re-scaling per frame makes band heights vary.
    float band_scale = band_count * lerp(0.5, 1.5, hash21(float2(t, 3.1)));
    float band = floor(uv.y * band_scale);
    float band_on = step(hash21(float2(band, t)), band_density * amp) * burst;
    if (band_on < 0.5)
        return clean;

    float2 px = uv * uv_size;
    px.x += (hash21(float2(band, t + 11.0)) - 0.5) * max_shift * amp * uv_size.x;

    float2 blk = floor(px / block_size);
    float r = hash21(blk + t * 0.37);

    // Broken motion vector: block is copied from a wrong place.
    float2 mv = (float2(hash21(blk + 1.7 + t), hash21(blk + 5.3 + t)) - 0.5) * block_size * 4.0;
    float2 src = px + mv * step(r, 0.3);

    // Lost high frequencies: block collapses to one flat color.
    float2 src_uv = src / uv_size;
    float2 flat_uv = (floor(src / block_size) + 0.5) * block_size / uv_size;
    src_uv = lerp(src_uv, flat_uv, step(0.6, r));

    float ca = block_size * 0.5 * amp / uv_size.x;
    float4 base = image.Sample(textureSampler, src_uv);
    float4 c;
    c.r = image.Sample(textureSampler, src_uv + float2(ca, 0.0)).r;
    c.g = base.g;
    c.b = image.Sample(textureSampler, src_uv - float2(ca, 0.0)).b;
    c.a = base.a;

    // DCT basis pattern ringing inside the block.
    float2 cell = frac(src / block_size);
    float2 k = floor(float2(hash21(blk + 9.1), hash21(blk + 2.9)) * 4.0) + 1.0;
    float dct = cos(cell.x * 3.14159 * k.x) * cos(cell.y * 3.14159 * k.y);
    c.rgb += dct * 0.12 * amp;

    float levels = lerp(4.0, 16.0, r);
    c.rgb = floor(c.rgb * levels) / levels;

    float luma = dot(c.rgb, float3(0.299, 0.587, 0.114));
    c.rgb = lerp(c.rgb, luma * tint_color.rgb * 1.5, tint_amount);

    return float4(saturate(c.rgb), c.a);
}
