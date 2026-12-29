// SPDX-License-Identifier: GPL-3.0-or-later
// Based on the UI fit and layout grouping algorithms in jmars125/xc3-recomp
// and jmars125/xcx-recomp (runtime/nvn_api_cmd.c), MIT, (c) 2026 Valiantsin Dzerakh.
// XC2 records transform parameters and patches an upload copy, never the guest block.
#define _CRT_SECURE_NO_WARNINGS
#include "display/xc2_ultrawide_ui.h"
#include "nxrt/nvn_record_hooks.h"
#include "nxrt/nvn_backend.h"
#include "nxrt/diag.h"
#include "nxrt/config.h"
#include "display/xc2_ultrawide_ui_math.h"
#include "nxrt/memory.h"
#include "nxrt/log.h"
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>

namespace xc2::display {
namespace {
using namespace nxrt::nvn;
uint64_t main_base;
std::atomic<unsigned> frame{0};
bool trace, edges;
std::atomic<float> hud_scale{1.0f};
RecordHooks hooks;

bool enabled(const char* key) {
    const char* value = std::getenv(key);
    return value && std::strcmp(value, "1") == 0;
}

void target(RecordState& s, int w, int h) {
    static std::atomic<unsigned> samples{0};
    if (trace && s.display && samples.load() < 4 && samples++ < 4)
        NXLOG_I("uw", "target %dx%d", w, h);
}

UiTransform uniform(RecordState& s, uint32_t, uint64_t addr, uint64_t size) {
    if (!addr || (size != 96 && size != 128 && size != 384) || s.subview) return {};
    const float sc = hud_scale.load(std::memory_order_relaxed);
    const bool do_scale = std::fabs(sc - 1.0f) > 1e-3f;
    if (!hooks.fit && !do_scale && !trace) return {};
    const auto g = game_viewport_info();
    const bool wide = g.base_h && g.base_w > 1.85f * g.base_h;
    const bool do_fit = hooks.fit && wide;
    if (!do_fit && !do_scale && !trace) return {};
    auto* c = nxrt::diag_thread_ctx();
    if (!c || c->x[30] != main_base + 0x8e7ae0) return {};
    const unsigned n = frame.load(std::memory_order_relaxed);
    const bool sample = trace && wide && n % 60 == 0 && n <= 54000;
    uint64_t fp = c->x[29];
    if (!fp || fp % 8 || !nxrt::mem::is_mapped(fp, 16)) return {};
    auto* stack = reinterpret_cast<const uint64_t*>(fp);
    if (stack[1] != main_base + 0x9253e4 || !nxrt::mem::is_mapped(addr, 32)) return {};
    float f[8];
    std::memcpy(f, reinterpret_cast<void*>(addr), sizeof f);
    uint64_t node = 0;
    unsigned caller = 0;
    unsigned depth = 0;
    // 3.0.1 draw traversal: 0x922ba0 saves its caller's x19 at fp+16.
    // Follow the nested lists to the last 0x9214a0 frame below 0x90fab4.
    if (sample || do_fit || do_scale) {
        char path[512];
        path[0] = 0;
        int pos = 0;
        bool root = false;
        for (int i = 0; i < 32 && pos < 460; ++i) {
            if (!fp || fp % 8 || !nxrt::mem::is_mapped(fp, 32)) break;
            auto* p = reinterpret_cast<const uint64_t*>(fp);
            const unsigned lr = unsigned(p[1]-main_base);
            if (i == 1) caller = lr;
            if (sample) pos += std::snprintf(path+pos, sizeof path-pos, "%x/", lr);
            if (lr == 0x9214a0) {
                node = p[2];

                ++depth;
            }
            if (sample && lr == 0x9214a0) pos += std::snprintf(path+pos, sizeof path-pos, "[%x]", unsigned(p[2]));
            if (lr == 0x90fab4) { root = true; break; }
            if (p[0] <= fp) break;
            fp = p[0];
        }
        if (!root) node = 0;
        if (sample) NXLOG_I("uw", "f%u u%llu %.4f %.4f %.4f %.4f %s", n, (unsigned long long)size, f[0], f[3], f[5], f[7], path);
    }
    for (float v : f) if (!std::isfinite(v)) return {};
    if ((!do_fit && !do_scale) || f[2] != 0 || f[6] != 0) return {};
    const bool is_full_bg = f[0] >= 1.99f && f[5] <= -1.99f &&
                            std::fabs(f[3]+1) < .01f && std::fabs(f[7]-1) < .01f;
    const float k = do_fit ? (16.f/9.f) * g.base_h / g.base_w : 1.0f;
    float pivot = 0;
    if (!is_full_bg && do_fit && node && uw::marker_pivot(size, depth, caller, f, pivot)) {
        // Equivalent to 1/k precompensation about the screen centre,
        // without scaling the text itself or modifying guest memory.
        if (sample) NXLOG_I("uw", "marker %u %x %.5f", n, caller, pivot);
        return {k, (1.f-k) * pivot};
    }
    if (!is_full_bg && size == 384) return {};
    int side = 0;
    bool clip_bg = false;
    if ((do_fit || do_scale) && node) {
        static thread_local uw::Layout layouts[128];
        const unsigned start = unsigned(node >> 11) % 128;
        for (unsigned i = 0; i < 128; ++i) {
            auto& layout = layouts[(start + i) % 128];
            if (!layout.node || layout.node == node || n - layout.frame > 1) {
                if (is_full_bg) {
                    layout.note_fullscreen_bg(node, n);
                    return {};
                }
                if (edges || do_scale) side = layout.observe(node, n, f);
                clip_bg = do_fit && layout.is_fullscreen_bg(node, n);
                break;
            }
        }
    }
    if (is_full_bg) return {};
    if (do_scale && side != 0) {
        const float sx = k * sc;
        const float sy = sc;
        const float ax = (do_fit && edges) ? float(side) : (float(side) * k);
        const float ay = (f[7] >= 0.0f) ? 1.0f : -1.0f;
        return {sx, ax - float(side) * sx, sy, ay * (1.0f - sy)};
    }
    if (!do_fit) return {};
    return {k, (edges ? side : 0) * (1.f - k), 1.0f, 0.0f, clip_bg};
}

bool rect(RecordState& s, bool viewport, float* r) {
    const float sc = hud_scale.load(std::memory_order_relaxed);
    const bool do_scale = std::fabs(sc - 1.0f) > 1e-3f;
    if (!hooks.fit && !do_scale) return false;
    const auto g = game_viewport_info();
    const bool wide = g.base_h && g.base_w > 1.85f * g.base_h;
    const bool do_fit = hooks.fit && wide;
    if ((!do_fit && !do_scale) || !g.base_h) return false;
    const float canvas = g.base_h * (16.f/9.f);

    const bool full = r[0] == 0 && r[1] == 0 && r[2] >= g.base_w-1.f && r[3] >= g.base_h-1.f;
    if (viewport) s.subview = !full;
    if (full) return false;
    const bool is_map = uw::minimap(r, float(g.base_h));
    bool changed = false;
    if (do_fit && r[0] >= -1 && r[0]+r[2] <= canvas+1) {
        const int side = edges && is_map ? 1 : 0;
        r[0] += uw::offset(float(g.base_w), float(g.base_h), side);
        changed = true;
    }
    if (do_scale && is_map) {
        const float anchor_x = (do_fit && edges) ? float(g.base_w)
                             : do_fit            ? (uw::offset(float(g.base_w), float(g.base_h), 0) + canvas)
                             : wide              ? canvas
                                                 : float(g.base_w);
        r[0] = anchor_x - (anchor_x - r[0]) * sc;
        r[1] = r[1] * sc;
        r[2] *= sc;
        r[3] *= sc;
        changed = true;
    }
    return changed;
}
void present() { frame.fetch_add(1, std::memory_order_relaxed); }
}
void set_ui_scale_live(float scale) {
    const float clamped = std::clamp(std::isfinite(scale) ? scale : 1.0f, 0.50f, 1.25f);
    hud_scale.store(clamped, std::memory_order_relaxed);
    NXLOG_I("uw", "ui_scale -> %.2f (live)", clamped);
}
void arm_ultrawide_ui(uint64_t base, int width, int height) {
    trace = enabled("XC2_UW_TRACE");
    const bool fit = nxrt::config_get_bool("xc2", "uw_ui_fit", true);
    const float raw_scale = static_cast<float>(nxrt::config_get_double("xc2", "ui_scale", 1.0));
    const float init_scale = std::clamp(std::isfinite(raw_scale) ? raw_scale : 1.0f, 0.50f, 1.25f);
    hud_scale.store(init_scale, std::memory_order_relaxed);
    edges = nxrt::config_get_bool("xc2", "uw_ui_edges", true);
    main_base = base;
    hooks = {fit, target, uniform, rect, present};
    record_hooks = &hooks;
    if (trace || fit || std::fabs(init_scale - 1.0f) > 1e-3f)
        NXLOG_I("uw", "base %dx%d fit=%d edges=%d ui_scale=%.2f trace=%d", width, height, fit, edges, init_scale, trace);
}
}
