// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cmath>
#include <cstdint>

namespace xc2::display::uw {
// In the 3.0.1 field overlay, the 64-unit diamond, name plate,
// glyph and text are children of one projected marker. Their UBOs
// already include camera interpolation. Recover the same pivot from
// each row instead of reading the next tick's layout position.
inline bool marker_pivot(uint64_t bytes, unsigned depth, unsigned caller,
                         const float* f, float& pivot) {
    const float w = f[0]*640.f, h = -f[5]*360.f;
    auto near = [](float v, float ref) { return std::abs(v-ref) < .2f; };
    if (f[1] != 0 || f[4] != 0) return false;
    float offset = 0;
    if (depth == 4 && caller == 0x916794 && bytes == 128 && near(w,64) && near(h,64))
        offset = 0;
    else if (depth == 5 && caller == 0x916a7c && bytes == 384 && near(w,208) && near(h,64))
        offset = 0;
    else if (depth == 4 && caller == 0x916b74 && bytes == 128 && near(w,48) && near(h,48))
        offset = 7;
    else if (depth == 6 && caller == 0x91cdb8 && bytes == 128 && near(h,24) &&
             (near(w,384) || near(w,288)))
        offset = 58;
    else
        return false;
    pivot = f[3] + (32.f-offset)/640.f;
    return true;
}

// XC2's minimap is a square 200 units wide at (1080,70) in 1280x720 units.
inline bool minimap(const float* r, float h) {
    float u = h / 720;
    return std::abs(r[0]-1080*u) <= 1 && std::abs(r[1]-70*u) <= 1 &&
           std::abs(r[2]-200*u) <= 1 && std::abs(r[3]-200*u) <= 1;
}

inline float offset(float w, float h, int side) {
    return std::round((w - h*(16.f/9.f)) * .5f * (1 + side));
}

// Use the outermost layout's previous frame. Require the field's actual
// clock, map ring or controller hints. World labels can also be near an edge.
struct Layout {
    uint64_t node = 0;
    unsigned frame = 0;
    int side = 0, candidate = 0;
    bool mixed = false;
    bool fullscreen_bg = false;
    void reset_if_needed(uint64_t id, unsigned now) {
        if (id != node || now - frame > 1) *this = Layout{id, now};
        if (frame != now) {
            side = mixed ? 0 : candidate;
            candidate = 0;
            mixed = false;
            fullscreen_bg = false;
            frame = now;
        }
    }
    void note_fullscreen_bg(uint64_t id, unsigned now) {
        reset_if_needed(id, now);
        fullscreen_bg = true;
    }
    bool is_fullscreen_bg(uint64_t id, unsigned now) const {
        return node == id && frame == now && fullscreen_bg;
    }
    int observe(uint64_t id, unsigned now, const float* f) {
        reset_if_needed(id, now);
        const float x = f[3], y = f[7];
        int vote = 0;
        if (std::abs(x-.84375f)<.003f && std::abs(y-.52778f)<.003f &&
            std::abs(f[0]-.46875f)<.003f) vote = 1;
        if (std::abs(x-.4875f)<.003f && std::abs(y-.875f)<.003f &&
            std::abs(f[0]-.5125f)<.003f) vote = 1;
        if (std::abs(y+.84167f)<.004f && std::abs(f[0]-.05f)<.003f && std::abs(x)>.89f)
            vote = x < 0 ? -1 : 1;
        if (vote && candidate && candidate != vote) mixed = true;
        if (vote) candidate = vote;
        // A map viewport is shifted immediately. Keep the first ring in sync.
        return mixed ? 0 : (side ? side : candidate);
    }
};
}
