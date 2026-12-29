// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>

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
    bool operator==(const UiTransform&) const = default;
};
struct RecordHooks {
    bool fit;
    void (*target)(RecordState&, int, int);
    UiTransform (*uniform)(RecordState&, uint32_t, uint64_t, uint64_t);
    bool (*rect)(RecordState&, bool, float*);
    void (*present)();
};
extern const RecordHooks* record_hooks;
}
