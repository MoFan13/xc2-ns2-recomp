// SPDX-License-Identifier: GPL-3.0-or-later
#include "../src/display/xc2_ultrawide_ui_math.h"
#include "../../third_party/fefw-recomp/runtime/include/nxrt/nvn_record_hooks.h"
#include <cassert>
#include <initializer_list>

int main() {
    using namespace xc2::display::uw;
    // Real moving-camera case: the four pieces must translate together.
    for (float anchor : {-.92f, -.6441f, 0.f, .53f, .94f}) {
        auto check = [&](unsigned size, unsigned depth, unsigned caller, float w, float h, float offset) {
            float f[] = {w/640, 0, 0, anchor+(offset-32)/640, 0, -h/360};
            float pivot = 0;
            assert(marker_pivot(size, depth, caller, f, pivot));
            assert(std::abs(pivot-anchor)<1e-6f);
            for (float k : {.5f, .75f, 16.f/21, 1.f}) {
                const float x = f[3]*k + (1-k)*pivot;
                assert(std::abs(x - (anchor+(offset-32)*k/640)) < 1e-6f);
            }
            assert(!marker_pivot(size, depth-1, caller, f, pivot));
            assert(!marker_pivot(size, depth, 0, f, pivot));
        };
        check(128,4,0x916794,64,64,0);
        check(384,5,0x916a7c,208,64,0);
        check(128,4,0x916b74,48,48,7);
        check(128,6,0x91cdb8,384,24,58);
        check(128,6,0x91cdb8,288,24,58);
    }
    float map[] = {1620,105,300,300};
    assert(minimap(map, 1080));
    assert(map[0]+offset(2560,1080,0) == 1940);
    assert(map[0]+offset(2560,1080,1) == 2260);
    assert(offset(3440,1440,1) == 880);
    assert(offset(3840,1080,1) == 1920);
    assert(offset(1920,1080,1) == 0);
    map[2] = 225;
    assert(!minimap(map, 1080));
    Layout layout;
    float ring[] = {.46875f,0,0,.84375f,0,0,0,.52778f};
    float name[] = {.2f,0,0,.85f,0,0,0,.5f};
    assert(layout.observe(1,0,name) == 0);
    assert(layout.observe(2,0,ring) == 1);
    assert(layout.observe(2,1,name) == 1);
    assert(layout.observe(2,3,name) == 0);
    float hint[] = {.05f,0,0,-.96094f,0,0,0,-.84167f};
    assert(layout.observe(3,3,hint) == -1);
    assert(layout.observe(3,3,ring) == 0);

    // 384-byte 3-slice nameplate UBO: slice 0 (left cap = 64) and slice 1
    // (right cap = 144) are pre-scaled by k by the game; slice 2 is the
    // stretchable middle (1 - s0 - s1). patch_ui_ubo scales row[0] by k and
    // restores both end-cap fractions so the diamond stays 1:1 square at 21:9 & 32:9.
    for (float k : {16.f / 21.f, 0.5f}) {
        for (float panel_w : {208.f, 320.f}) {
            float u[96] = {};
            const float anchor = 0.5859375f;
            u[0] = panel_w / 640.f;
            u[3] = anchor - 32.f / 640.f;
            u[5] = -64.f / 360.f;
            const float s0 = (64.f / panel_w) * k;
            const float s1 = (144.f / panel_w) * k;
            const float s2 = 1.f - s0 - s1;
            u[8] = s0;  u[9] = 0.9999999f; u[10] = 0.f;
            u[12] = s1; u[13] = 1.f;       u[14] = s0 + s2;
            u[16] = s2; u[17] = 1.f;       u[18] = s0;
            nxrt::nvn::patch_ui_ubo(u, sizeof u, 384, {k, (1.f - k) * anchor});
            const float diamond_w = u[0] * u[8];
            assert(std::abs(diamond_w - (64.f / 640.f) * k) < 1e-5f);
            const float diamond_cx = u[3] + 0.5f * diamond_w;
            assert(std::abs(diamond_cx - anchor) < 1e-5f);
            assert(std::abs(u[8] + u[12] + u[16] - 1.f) < 1e-5f);
            assert(std::abs(u[18] - u[8]) < 1e-5f);
            assert(std::abs(u[14] - (u[8] + u[16])) < 1e-5f);
        }
    }

    // #222 HUD scale: row 0 and row 1 both scale and shift cleanly around corner anchor.
    {
        float u[8] = {0.46875f, 0.f, 0.f, 0.84375f, 0.f, -0.5f, 0.f, 0.52778f};
        const float k = 16.f / 21.f, s = 0.8f;
        nxrt::nvn::patch_ui_ubo(u, sizeof u, 128, {k * s, 1.f - k * s, s, 1.f - s});
        assert(std::abs(u[0] - 0.46875f * k * s) < 1e-6f);
        assert(std::abs(u[3] - (0.84375f * k * s + 1.f - k * s)) < 1e-6f);
        assert(std::abs(u[5] - (-0.5f * s)) < 1e-6f);
        assert(std::abs(u[7] - (0.52778f * s + 1.f - s)) < 1e-6f);
    }
}
