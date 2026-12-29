// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>
namespace xc2::display {
void arm_ultrawide_ui(uint64_t base, int width, int height);
void set_ui_scale_live(float scale);
}
