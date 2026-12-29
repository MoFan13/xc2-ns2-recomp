# XC2 NS2 Recomp v0.6.1 — Maintenance, Stability & Ultrawide UI Polish

> **Built out of love. Please support the official release and the future of the Xenoblade series.**

## Which file do I download?

| file | what it is | do I need it? |
|---|---|---|
| `XC2-package-dist-0.6.1.zip` | full player package: `0.6.1` launcher, `xc2_rt.dll`, `xc2_setup.py`, `tools/pbr` workbench, full toolchain | **yes** — new installs, manual upgrades, or `v0.2.2+` one-click **About → Updates** |
| `xc2-launcher-0.6.1-src.zip` | launcher source code | no |

*(Exact SHA-256 checksums are in `SHA256SUMS.txt` on the release page.)*

---

This will likely be our final release of 2026. Landing on `0.6.1` feels like a quiet reminder—since June 1 is Children's Day back home—to never lose that earnest, wide-eyed heart we started this project with, no matter how deep we get into the code. Wishing everyone a happy New Year heading into 2027: may the coming year bring you health, freedom, and peace, may the Xenoblade community keep thriving, and here's hoping the next chapter of the series reaches new heights.

`v0.6.1` is a modest, down-to-earth maintenance update—not a big milestone like `0.4`, `0.5`, or `0.6`. Rather than chasing headline features, this release is focused on fixing real issues players hit on `v0.6.0`, bringing proper ultrawide UI layout and HUD controls, and tightening up our third-party licensing and packaging hygiene.

A heartfelt thank-you to everyone who filed reports, tested workarounds, and stuck with us through multi-round A/B diagnostics—especially on hardware and aspect ratios we do not have on our own dev machine. Several of the toughest fixes in this release simply would not have happened without your patience and persistence.

---

## 1. Stability, Rendering & Gameplay Fixes

- **RTX 50-series / 21:9 `VK_ERROR_DEVICE_LOST` ([#278](https://github.com/weile10000/xc2-ns2-recomp/issues/278))**: Fixed an in-flight GPU use-after-free where the PBR Semantic Material ID slot-7 target (`g_pbr_sem_img`) was destroyed synchronously when a secondary view rendered at another resolution (e.g. `2292x960` alongside `344x256` / `688x512`). Replaced it with a 4-slot per-resolution cache retired via `defer_destroy()`, gated the pass on PBR lighting actually being enabled, and fixed the `report.py` `link-stamp mismatch` false positive on fresh installs.
- **Walking FPS Drops / Texture Upload Storms ([#294](https://github.com/weile10000/xc2-ns2-recomp/issues/294))**: Added render-thread content-hash `VkImage` reuse and a bounded LRU recycle cache for immutable BC/ASTC textures, eliminating repeated re-upload stalls while exploring.
- **Built-in TAAU Edge & Disocclusion Darkening**: Fixed L-shaped edge shadow bands and dark disocclusion trails on `SRC_ALPHA`-composited scenes (such as Blade Resonance) by writing an opaque `alpha = 1.0` output image alongside the accumulated history buffer.
- **Blade Field Leader Weapon-Draw Softlock ([#301](https://github.com/weile10000/xc2-ns2-recomp/issues/301))**: Automatically hands field control back to the Driver on weapon draw in the main story so battle entry no longer stalls when exploring as a Blade.
- **Dual Aegis Companion Polish ([#295](https://github.com/weile10000/xc2-ns2-recomp/issues/295))**: Replaced fixed-tick breadcrumbs with frame-rate-independent spacing, gentler start/stop settling (eliminating 180° turnaround glitches), and subtle Pyra/Mythra positioning variation.
- **PBR, Dithering & Display Fixes**:
  - Scaled clip-space 4×4 screen-door dither shaders by render scale ([#293](https://github.com/weile10000/xc2-ns2-recomp/issues/293)).
  - Preserved 6-MRT pre-lit surfaces during deferred PBR takeover (fixes dark architectural silhouettes on the Torna title screen).
  - Fixed cutscene DoF fallback blur ([#273](https://github.com/weile10000/xc2-ns2-recomp/issues/273)), blocked point-light shadows ([#270](https://github.com/weile10000/xc2-ns2-recomp/issues/270)), and froxel flicker / fill orbs ([#272](https://github.com/weile10000/xc2-ns2-recomp/issues/272)).
  - Added recovery for late Win32 fullscreen bounds drift after play mode starts ([#277](https://github.com/weile10000/xc2-ns2-recomp/issues/277)).
- **Conduit Suite & Launcher Fixes**:
  - **Fitting Room / Transmog ([#300](https://github.com/weile10000/xc2-ns2-recomp/issues/300))**: Recognizes equipped Common Blades, preserves camera framing, and shifts the preview clear of popovers.
  - **Studio (`Ontos`)**: Evaluates per-frame dynamic submesh visibility (`model_unk1.items2` / `ext_mesh`), fixing overlapping clothing/props on Blades such as Ursula, Perceval, KOS-MOS, and T-elos.
  - **Launcher**: Dynamically binds the Play page "What's New" version label instead of showing a hardcoded version.

---

## 2. 21:9 / 32:9 Ultrawide UI Fitting & HUD Controls ([#222](https://github.com/weile10000/xc2-ns2-recomp/issues/222))

- **Ultrawide UI Fitting (enabled by default on ultrawide, 16:9 unaffected)**: Anchors corner field HUD elements cleanly to the screen edges, restores 1:1 diamond proportions on 3-slice field nameplates, removes the 16:9 F2 scrim border, and clips fullscreen-backdrop main menu parallax layers cleanly inside the 16:9 menu frame.
  - *Note*: The legacy centered-UI path remains available (`[xc2] uw_ui_fit = false`) as a fallback while we incrementally finish remaining edge cases (such as combat HP bars and certain quest markers) in future updates.
- **Live HUD Scale & Hide 2D HUD ([#222](https://github.com/weile10000/xc2-ns2-recomp/issues/222))**:
  - Added a live **HUD Scale** slider (`50%–125%`, 5% steps) in **F1 → Display** and the Launcher.
  - Added a standalone session-only **Hide 2D HUD** toggle in **F1 → Display** and a global **`F8`** hotkey (synced cleanly with Free Camera `H`).

### Ultrawide UI Lineage & Credits

Our ultrawide UI layout and anchoring approach stands on the shoulders of prior community work across the Xenoblade recompilation ecosystem:

```text
Valiantsin Dzerakh (jmars125) — jmars125/xcx-recomp (MIT)
    │  ui_fit / ui_shift, layout grouping & edge-anchoring design
    ▼
Valiantsin Dzerakh (jmars125) — jmars125/xc3-recomp (MIT)
    │  XC3 adaptation, perspective menus & world-projection compensation
    ▼
KazimeirzOdnowiciel — MorpheusCode117/xc3-ns2-recomp PR #16 (open / unmerged)
    │  NS2 / fefw-recomp runtime integration reference
    ▼
XC2 NS2 3.0.1 (this release)
    └─ XC2-specific recording hooks, upload-copy UBO patching, 3-slice nameplate
       restoration, main-menu 16:9 parallax clipping & live HUD scale
```

Full MIT license attribution is included in `licenses/jmars125-xc3-xcx-MIT.txt`. Note that PR #16 on `MorpheusCode117/xc3-ns2-recomp` was authored by `KazimeirzOdnowiciel` and remains unmerged upstream.

---

## 3. Packaging & Licensing Hygiene

- Switched media decoding to a pinned **LGPL FFmpeg SDK** build and bundled third-party license texts alongside the release package.
- Added automatic redaction for public diagnostic reports (`report.py`) and tightened release-package hygiene checks.

---

## Installing / upgrading

- **In-app (`v0.2.2+`)**: Open the Launcher → **About → Updates** for one-click update.
- **Manual**: Extract `XC2-package-dist-0.6.1.zip` over your existing install folder—your saves, mods, and shader cache are preserved.

---

## Credits & legal notice

- **Ultrawide UI lineage** — **Valiantsin Dzerakh (`jmars125`)** ([jmars125/xcx-recomp](https://github.com/jmars125/xcx-recomp), [jmars125/xc3-recomp](https://github.com/jmars125/xc3-recomp), MIT) and **`KazimeirzOdnowiciel`** ([MorpheusCode117/xc3-ns2-recomp#16](https://github.com/MorpheusCode117/xc3-ns2-recomp/pull/16), open / unmerged).
- **Community testing & reports** — Special thanks to **@Minerva2024** ([#278](https://github.com/weile10000/xc2-ns2-recomp/issues/278)) and everyone who submitted logs, saves, and diagnostic reports across [#222](https://github.com/weile10000/xc2-ns2-recomp/issues/222), [#270](https://github.com/weile10000/xc2-ns2-recomp/issues/270), [#272](https://github.com/weile10000/xc2-ns2-recomp/issues/272), [#273](https://github.com/weile10000/xc2-ns2-recomp/issues/273), [#277](https://github.com/weile10000/xc2-ns2-recomp/issues/277), [#278](https://github.com/weile10000/xc2-ns2-recomp/issues/278), [#293](https://github.com/weile10000/xc2-ns2-recomp/issues/293), [#294](https://github.com/weile10000/xc2-ns2-recomp/issues/294), [#295](https://github.com/weile10000/xc2-ns2-recomp/issues/295), [#300](https://github.com/weile10000/xc2-ns2-recomp/issues/300), and [#301](https://github.com/weile10000/xc2-ns2-recomp/issues/301).
- **Upstream & references** — **[nxrecomp](https://github.com/drakolordx7/nxrecomp)**, `Goldoire/fefw-recomp` *(vendored fork in `third_party/fefw-recomp/`)*, **Ryujinx** (MIT), **[xc3_lib](https://github.com/ScanMountGoat/xc3_lib)** (MIT), **[@capibawa](https://github.com/capibawa)** (`nxnative`), **[AksharDP/xc2-recomp](https://github.com/AksharDP/xc2-recomp)**, **[Lichii](https://github.com/zortos293/Lichii)**, and **[Skyrim Community Shaders](https://github.com/doodlum/skyrim-community-shaders)**. Third-party libraries keep their own licences — see `licenses/` and `THIRD_PARTY_NOTICES.md`.
- **Licence** — **GPL-3.0-or-later**. Nothing here grants any rights to Nintendo's game code or assets.
- **Legal** — An independent, non-commercial fan project. Not affiliated with, sponsored by, or endorsed by Nintendo or MONOLITH SOFT. *Xenoblade Chronicles*, *Xenoblade Chronicles 2*, *Nintendo Switch* and *Nintendo Switch 2* are trademarks of Nintendo.

---

# XC2 NS2 重编译 v0.6.1 —— 维护、稳定性修复与超宽 UI 适配

> **始于热爱，请支持正版，为了《异度神剑》系列的未来。**

## 我该下哪个文件？

| 文件 | 是什么 | 需要吗 |
|---|---|---|
| `XC2-package-dist-0.6.1.zip` | 完整玩家包：`0.6.1` 启动器、`xc2_rt.dll`、`xc2_setup.py`、`tools/pbr` 工作台与完整工具链 | **要** —— 全新安装、手动覆盖升级，或 `v0.2.2+` 启动器内一键更新 |
| `xc2-launcher-0.6.1-src.zip` | 启动器源码 | 不用 |

*（精确 SHA-256 校验值见发布页的 `SHA256SUMS.txt`。）*

---

这大概是本项目在 2026 年的最后一个版本了。刚好落到 `0.6.1` 这个数字，倒像是在提醒自己——不管折腾了多少代码，都别丢了最初那颗像少年一样的赤诚之心，也拿这句话和大家共勉。提前祝各位 2027 元旦快乐，新的一年顺遂、自由、健康、平安；也祝异度社区越来越热闹、一直保有这份朝气，期待《异度神剑》系列新作能把系列带向新的高度。

先交个底：`v0.6.1` 是一次踏踏实实的维护与修坑更新，没有 `0.4`、`0.5`、`0.6` 那样的大块头新里程碑，也不打算拿版本号凑热闹。这一版做的事很朴素：把大家在 `v0.6.0` 里踩到的真问题一个个修扎实、把超宽屏 UI 适配和 HUD 自由度补上，再把第三方许可与发行包合规收拾干净。

真心感谢每一位愿意提交日志、帮我们一轮轮做对照测试的朋友——尤其是那些我们自己开发机上根本没有的硬件与分辨率组合。这版里好几个最棘手的坑，如果没有你们的耐心、执着和一份份完整的诊断包，我们靠猜是绝对定位不到的。

---

## 一、稳定性、渲染与玩法修复

- **RTX 50 系 / 21:9 `VK_ERROR_DEVICE_LOST`（[#278](https://github.com/weile10000/xc2-ns2-recomp/issues/278)）**：修掉一处在飞 GPU Use-After-Free——PBR 语义材质 ID 的槽位 7 渲染目标（`g_pbr_sem_img`）此前是单实例，遇到不同分辨率的子视图（如 `2292x960` 主画面旁出现 `344x256` / `688x512`）时会同步销毁正在 GPU 执行中的 `VkImage`。现已改为 4 槽按分辨率缓存并通过 `defer_destroy()` 安全延迟释放，同时给该通道加上 PBR 照明开关门控，并顺带修复了全新安装下 `report.py` 的 `link-stamp mismatch` 误报。
- **跑图掉帧 / 纹理重复上传风暴（[#294](https://github.com/weile10000/xc2-ns2-recomp/issues/294)）**：为不可变 BC/ASTC 纹理加入渲染线程内容哈希复用与有界 LRU 回收缓存，消除探索走路时反复重传纹理造成的卡顿。
- **内置 TAAU 边缘 L 形暗带与去遮挡黑影**：在 `SRC_ALPHA` 合成场景（如异刃调谐展示段）中，与历史累积缓冲并行输出不透明 `alpha = 1.0` 图像，彻底消除镜头高速甩动时的边缘暗带与轮廓黑影。
- **异刃领队拔刀卡死（[#301](https://github.com/weile10000/xc2-ns2-recomp/issues/301)）**：正篇中以异刃领队跑图时，拔刀瞬间自动平滑交回御刃者操控，不再中断进战流程。
- **双圣杯随行质感打磨（[#295](https://github.com/weile10000/xc2-ns2-recomp/issues/295)）**：改用帧率无关的跟随步调与更自然的启停稳停逻辑（彻底消除起停 180° 倒车转身），并微调焰/光的伴随站位细节。
- **PBR、抖动透明与显示修复**：
  - 按渲染倍率缩放裁剪空间 4×4 屏幕门抖动透明着色器（[#293](https://github.com/weile10000/xc2-ns2-recomp/issues/293)）。
  - 延迟 PBR 接管阶段保留 6-MRT 预烘焙表面，修复黄金国 DLC 标题界面建筑发黑。
  - 修复过场景深回退模糊（[#273](https://github.com/weile10000/xc2-ns2-recomp/issues/273)）、遮挡点光源阴影（[#270](https://github.com/weile10000/xc2-ns2-recomp/issues/270)）与体积雾闪烁/光球（[#272](https://github.com/weile10000/xc2-ns2-recomp/issues/272)）。
  - 增加游玩模式启动后 Win32 全屏窗口边界漂移的自动恢复（[#277](https://github.com/weile10000/xc2-ns2-recomp/issues/277)）。
- **Conduit 套件与启动器修复**：
  - **试衣间 / 武器幻化（[#300](https://github.com/weile10000/xc2-ns2-recomp/issues/300)）**：支持识别已装备的普通异刃、保留镜头构图，并将预览位置避开浮层遮挡。
  - **鉴赏室（`Ontos`）**：逐帧评估 `model_unk1.items2` / `ext_mesh` 动态子网格可见性，修复宫比罗、婆娑罗、KOS-MOS、T-elos 等异刃的道具/衣摆重叠问题。
  - **启动器**：游玩页「更新说明」版本号改为动态绑定，不再硬编码旧版本号。

---

## 二、21:9 / 32:9 超宽屏 UI 适配与 HUD 控制（[#222](https://github.com/weile10000/xc2-ns2-recomp/issues/222)）

- **超宽屏 UI 适配（超宽屏默认开启，16:9 零影响）**：将四角大地图/HUD 元素自然贴合屏幕边缘、还原 3-slice 场景名牌的 1:1 正菱形端盖、去掉 F2 面板残留的 16:9 边框，并对系统主菜单全屏天幕下的视差巨神兽图层做居中 16:9 裁剪，不再探框露硬边。
  - *说明*：老的居中 UI 路径依然作为安全阀保留（可在 `nxrt.ini` 设 `[xc2] uw_ui_fit = false` 随时切回）；战斗血条与部分任务标记等剩余边角场景会在后续版本继续增量补齐。
- **实时 HUD 缩放与一键隐藏 2D HUD（[#222](https://github.com/weile10000/xc2-ns2-recomp/issues/222)）**：
  - 在 **F1 → 显示** 与启动器中新增实时 **HUD 缩放** 滑条（`50%–125%`，5% 步进）。
  - 在 **F1 → 显示** 新增仅本次会话生效的 **隐藏 2D HUD** 开关，并配全局 **`F8`** 快捷键（与自由相机 `H` 状态联动）。

### 超宽 UI 技术脉络与致谢

本版的超宽屏 UI 布局分组与边缘锚定思路，建立在《异度神剑》重编译社区多位前辈工作的积累之上，在此向原链路的每一位作者致以诚挚谢意：

```text
Valiantsin Dzerakh (jmars125) — jmars125/xcx-recomp (MIT)
    │  ui_fit / ui_shift、布局分组与边缘判定原始设计
    ▼
Valiantsin Dzerakh (jmars125) — jmars125/xc3-recomp (MIT)
    │  XC3 适配、透视菜单与世界投影补偿
    ▼
KazimeirzOdnowiciel — MorpheusCode117/xc3-ns2-recomp PR #16（open / 尚未合入）
    │  NS2 / fefw-recomp 运行时接入参考
    ▼
XC2 NS2 3.0.1（本版实现）
    └─ 面向 XC2 的录制期钩子、上传副本 UBO 修补、3-slice 名牌端盖还原、
       主菜单 16:9 视差裁剪与实时 HUD 缩放
```

完整 MIT 许可声明随附于仓库及发行包的 `licenses/jmars125-xc3-xcx-MIT.txt`。特别说明：`MorpheusCode117/xc3-ns2-recomp` 的 PR #16 由 `KazimeirzOdnowiciel` 提出，目前在 `MorpheusCode117` 仓库中仍处于未合并状态。

---

## 三、发行包与开源合规整理

- 媒体解码统一切换至固定版本的 **LGPL FFmpeg SDK** 构建，并随发行包完整附带第三方开源许可声明。
- 为公开诊断报告（`report.py`）加入自动脱敏，并收紧发行包自检规范。

---

## 安装与升级

- **启动器内一键升级（`v0.2.2+`）**：打开启动器 → **关于 → 检查更新**。
- **手动升级**：将 `XC2-package-dist-0.6.1.zip` 解压覆盖到现有安装目录即可，存档、Mod 与着色器缓存均会自动保留。

---

## 致谢与法律声明

- **超宽 UI 脉络** —— **Valiantsin Dzerakh（`jmars125`）**（[jmars125/xcx-recomp](https://github.com/jmars125/xcx-recomp)、[jmars125/xc3-recomp](https://github.com/jmars125/xc3-recomp)，MIT）与 **`KazimeirzOdnowiciel`**（[MorpheusCode117/xc3-ns2-recomp#16](https://github.com/MorpheusCode117/xc3-ns2-recomp/pull/16)，open / 未合并）。
- **社区测试与反馈** —— 特别感谢 **@Minerva2024**（[#278](https://github.com/weile10000/xc2-ns2-recomp/issues/278)），以及在 [#222](https://github.com/weile10000/xc2-ns2-recomp/issues/222)、[#270](https://github.com/weile10000/xc2-ns2-recomp/issues/270)、[#272](https://github.com/weile10000/xc2-ns2-recomp/issues/272)、[#273](https://github.com/weile10000/xc2-ns2-recomp/issues/273)、[#277](https://github.com/weile10000/xc2-ns2-recomp/issues/277)、[#278](https://github.com/weile10000/xc2-ns2-recomp/issues/278)、[#293](https://github.com/weile10000/xc2-ns2-recomp/issues/293)、[#294](https://github.com/weile10000/xc2-ns2-recomp/issues/294)、[#295](https://github.com/weile10000/xc2-ns2-recomp/issues/295)、[#300](https://github.com/weile10000/xc2-ns2-recomp/issues/300)、[#301](https://github.com/weile10000/xc2-ns2-recomp/issues/301) 中提交日志、存档和诊断包的所有朋友。
- **上游与参考项目** —— **[nxrecomp](https://github.com/drakolordx7/nxrecomp)**、`Goldoire/fefw-recomp` *（本地分支位于 `third_party/fefw-recomp/`）*、**Ryujinx**（MIT）、**[xc3_lib](https://github.com/ScanMountGoat/xc3_lib)**（MIT）、**[@capibawa](https://github.com/capibawa)**（`nxnative`）、**[AksharDP/xc2-recomp](https://github.com/AksharDP/xc2-recomp)**、**[Lichii](https://github.com/zortos293/Lichii)** 与 **[Skyrim Community Shaders](https://github.com/doodlum/skyrim-community-shaders)**。第三方库各自保留其原许可协议，详见 `licenses/` 与 `THIRD_PARTY_NOTICES.md`。
- **许可协议** —— **GPL-3.0-or-later**。本项目不授予任何任天堂游戏代码或素材的使用权利。
- **法律声明** —— 独立、非商业的同人技术项目，与任天堂（Nintendo）及 MONOLITH SOFT 没有任何关联、赞助或背书关系。*Xenoblade Chronicles*、*Xenoblade Chronicles 2*、*Nintendo Switch* 与 *Nintendo Switch 2* 为任天堂注册商标。
