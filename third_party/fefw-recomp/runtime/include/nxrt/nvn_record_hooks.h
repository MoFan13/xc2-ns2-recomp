// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace nxrt::nvn {
// Installed once before guest recording begins. Per-list state avoids leaking
// viewport/target information between interleaved command buffers.
struct RecordState {
    bool display = false;
    bool subview = false;
};
// Transform metadata travels with the binding, never in guest memory.
struct UiTransform {
    float scale = 1, shift = 0;
    float scale_y = 1, shift_y = 0;
    bool clip_16_9 = false;
    uint8_t pad_[7] = {};  // keep sizeof(P_UiBind) 8-byte aligned for CmdList::emit()
    bool operator==(const UiTransform&) const = default;
    bool active() const { return scale != 1.0f || shift != 0.0f || scale_y != 1.0f || shift_y != 0.0f; }
};
static_assert(sizeof(UiTransform) == 24, "UiTransform must stay 8-byte aligned");

// Patch an upload copy of vertex UBO0 (never guest memory).
// For 384-byte 3-slice horizontal panels (e.g. XC2 field nameplates), the game
// already multiplies the fixed end-cap fractions in vec4[2..4] by the wide
// aspect ratio k = (16/9)/(W/H). After scaling row 0 by k, divide those cap
// fractions by k so the left diamond cap stays 1:1 square and centered on the
// shared marker pivot instead of shrinking by k^2.
inline void patch_ui_ubo(void* dst, size_t avail, size_t declared_size, const UiTransform& ui) {
    if (!dst || avail < 16 || !ui.active()) return;
    if (ui.scale != 1.0f || ui.shift != 0.0f) {
        float row[4];
        std::memcpy(row, dst, sizeof row);
        row[0] *= ui.scale;
        row[1] *= ui.scale;
        row[3] = row[3] * ui.scale + ui.shift;
        std::memcpy(dst, row, sizeof row);
    }
    if (avail >= 32 && (ui.scale_y != 1.0f || ui.shift_y != 0.0f)) {
        float row[4];
        std::memcpy(row, static_cast<const uint8_t*>(dst) + 16, sizeof row);
        row[0] *= ui.scale_y;
        row[1] *= ui.scale_y;
        row[3] = row[3] * ui.scale_y + ui.shift_y;
        std::memcpy(static_cast<uint8_t*>(dst) + 16, row, sizeof row);
    }
    const float aspect_k = (ui.scale_y > 0.0f) ? (ui.scale / ui.scale_y) : ui.scale;
    if (declared_size == 384 && avail >= 80 && aspect_k > 0.0f && aspect_k < 0.999f) {
        float s[12];
        std::memcpy(s, static_cast<const uint8_t*>(dst) + 32, sizeof s);
        const float s0 = s[0], s1 = s[4], s2 = s[8];
        const float o0 = s[2], o1 = s[6], o2 = s[10];
        if (std::fabs(s[1] - 1.0f) < 1e-2f &&
            std::fabs(s[5] - 1.0f) < 1e-2f &&
            std::fabs(s[9] - 1.0f) < 1e-2f &&
            std::fabs(o0) < 1e-3f &&
            std::fabs(o2 - s0) < 1e-2f &&
            std::fabs(o1 - (s0 + s2)) < 1e-2f &&
            std::fabs(o1 + s1 - 1.0f) < 1e-2f) {
            // Slice 0 (vec4[2]) is the fixed left cap, slice 1 (vec4[3]) is the
            // fixed right cap, and slice 2 (vec4[4]) is the stretchable middle.
            const float ns0 = s0 / aspect_k;
            const float ns1 = s1 / aspect_k;
            if (ns0 + ns1 <= 1.005f) {
                const float clamped_s0 = std::min(1.0f, ns0);
                const float clamped_s1 = std::min(1.0f - clamped_s0, ns1);
                const float ns2 = std::max(0.0f, 1.0f - clamped_s0 - clamped_s1);
                s[0] = clamped_s0;
                s[2] = 0.0f;
                s[8] = ns2;
                s[10] = clamped_s0;
                s[4] = clamped_s1;
                s[6] = clamped_s0 + ns2;
                std::memcpy(static_cast<uint8_t*>(dst) + 32, s, sizeof s);
            }
        }
    }
}

struct RecordHooks {
    bool fit;
    void (*target)(RecordState&, int, int);
    UiTransform (*uniform)(RecordState&, uint32_t, uint64_t, uint64_t);
    bool (*rect)(RecordState&, bool, float*);
    void (*present)();
};
extern const RecordHooks* record_hooks;
}
