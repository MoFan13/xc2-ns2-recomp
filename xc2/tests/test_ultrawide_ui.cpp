// SPDX-License-Identifier: GPL-3.0-or-later
#include "../src/display/xc2_ultrawide_ui_math.h"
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
}
