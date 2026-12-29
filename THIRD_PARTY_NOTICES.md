# Third-party notices

This repository contains and links against third-party software. Components that are checked in are listed with
their path; components fetched at build time by CMake (`FetchContent`, see
`third_party/fefw-recomp/runtime/cmake/gfx_deps.cmake`) are listed with their upstream projects.

## Checked into this repository

| component | path | licence |
|---|---|---|
| Ultrawide UI algorithms adapted from [xcx-recomp](https://github.com/jmars125/xcx-recomp/blob/c06624887db8edcc54f0ce6bc9dd6fdb16422951/runtime/nvn_api_cmd.c) and [xc3-recomp](https://github.com/jmars125/xc3-recomp/blob/6d6fe1db20a48daf9c642cab4ef47e23b2eb1bf0/runtime/nvn_api_cmd.c) by Valiantsin Dzerakh (jmars125) | `xc2/src/display/xc2_ultrawide_ui.cpp` | [MIT](licenses/jmars125-xc3-xcx-MIT.txt) |
| fefw-recomp runtime (fork of Goldoire/fefw-recomp) | `third_party/fefw-recomp` | **GPL-3.0** (see its `LICENSE` and `MODIFICATIONS.md`) |
| AMD FidelityFX API headers | `third_party/fefw-recomp/runtime/third_party/amd_ffx_api` | MIT (see its `LICENSE.txt`) |
| AMD FidelityFX API, frame generation | `third_party/fefw-recomp/runtime/third_party/amd_ffx_api_fg` | MIT (see its `LICENSE.txt`) |
| AMD FidelityFX FSR 1 | `third_party/fefw-recomp/runtime/third_party/ffx_fsr1` | MIT (see its `LICENSE.txt`) |
| NVIDIA Image Scaling | `third_party/fefw-recomp/runtime/third_party/nvidia_nis` | MIT (see its `LICENSE.txt`) |
| NVIDIA Streamline | `third_party/fefw-recomp/runtime/third_party/nvidia_streamline` | MIT (see its `license.txt`) |
| dav1d (movie decoding) | `third_party/fefw-recomp/runtime/third_party/dav1d` | BSD-2-Clause (see its `COPYING`) |
| DejaVu Sans (fonts) | `third_party/fefw-recomp/runtime/assets/fonts` | Bitstream Vera / public domain additions |
| Source Han Sans SC Regular (the HUD and overlay text face, shipped as `fonts\SourceHanSansSC-Regular.otf`) | `third_party/fefw-recomp/runtime/assets/fonts` | SIL OFL-1.1 (see `licenses/OFL-1.1.txt`); unmodified |
| Kenney input prompts | `third_party/fefw-recomp/runtime/assets/prompts` | CC0 |
| nxnative Opus HLE (ported into `x2_opus301.cpp`) | `xc2/src/x2_opus301.cpp` | **MIT** (see `LICENSE.nxnative.MIT`) |
| miniz (inflate for 3D navigation mesh) | `third_party/miniz` | MIT (see its `LICENSE`) |
| Skyrim Community Shaders (only the six-line multi-bounce AO approximation from its `package/Shaders/Common/Shading.hlsli` is derived; that formula is Jimenez et al. 2016) | `third_party/fefw-recomp/runtime/scripts/pbr_shaders/common/shading_math.glsl` | **GPL-3.0** (see the upstream `COPYING`: <https://github.com/doodlum/skyrim-community-shaders/blob/dev/COPYING>) |

## Shipped in the release package

All license texts required for shipped binaries and statically linked runtime libraries are copied into `licenses\`
inside the release package so the unpacked archive is self-contained without broken repository-relative paths.

| component | where | licence |
|---|---|---|
| SPIRV-Tools `spirv-val.exe` (the harness validates every translated shader with it) | `tools\spirv-val\` | Apache-2.0 (see its `LICENSE.txt` there) |
| FFmpeg, shared LGPL build `XC2-FFmpeg-LGPL-7ddf7bc8-01` (`avcodec-63.dll`, `avutil-61.dll`, `swresample-7.dll`: AV1/VP8/VP9 hardware decoders + Opus decoder) | `runtime\` next to `xc2_boot.exe` | **LGPL-2.1-or-later**; full text in `licenses\FFMPEG-LICENSE.txt`, notices in `licenses\FFMPEG-NOTICE.txt` and `licenses\ffmpeg\` |

FFmpeg is built unmodified from upstream commit `7ddf7bc8a482cf28b4fab2e63b7093ba35cb6a80` with `--disable-gpl`,
`--disable-version3`, `--disable-nonfree`, and `--enable-shared` (retaining only AV1, VP8, VP9, and Opus decoders/parsers
plus D3D11VA, Vulkan Video, and NVDEC hardware acceleration; external build headers: Vulkan-Headers `1.4.363.0` and
nv-codec-headers `f2053071`). The runtime (`xc2_rt.dll`, GPL-3.0-or-later) dynamically links `avcodec-63.dll` and
`avutil-61.dll`, keeping the combination GPL-3.0-or-later compatible while preserving dynamic library replaceability.
The matching corresponding source archive (`XC2-FFmpeg-01-source.zip`, with reproducible build instructions in
`PUBLIC-BUILD.md` and pinned SHA-256 checksums) is distributed alongside the release binaries on the same GitHub Release
page.

## Tool sources

The tools under `third_party/fefw-recomp/tools/` keep their licence copies next to the material they cover:

| material | licence file | licence | what it is |
|---|---|---|---|
| Sascha Willems' Vulkan samples (commit `1cbc8d87`) | `tools/shaders/licenses/LICENSE.SaschaWillems-Vulkan.MIT` | MIT | the stand-in shader corpus in `tools/shaders/corpus/sascha_dksh/` is **compiled from** those samples' GLSL |
| Mesa NAK (`src/nouveau/compiler/nak/sm70_encode.rs`) | `tools/shaders/licenses/LICENSE.mesa-nak.MIT` | MIT | used by `tools/shaders/ampere/decoder`: the Volta+ encoders were **inverted into decode rules** (opcodes, field positions, modifier encodings); no source copied |
| Ryujinx / Ryubing | `tools/shaders/licenses/LICENSE.Ryubing.MIT`, `tools/tiling/licenses/LICENSE.Ryubing.MIT` | MIT | the shader translator packages and the tiling tables |
| SuperMarioWonderRecomp (BelmanteGu) | `tools/shaders/licenses/LICENSE.SuperMarioWonderRecomp.MIT`, `tools/tiling/licenses/LICENSE.SuperMarioWonderRecomp.MIT` | MIT | recompilation findings that both tools cross-check against |
| smo-recomp | `tools/shaders/licenses/LICENSE.smo-recomp.GPL-3.0` | GPL-3.0 | reference findings |
| astc-encoder | `tools/textures/licenses/LICENSE.astc-encoder.Apache-2.0` | Apache-2.0 | the ASTC encoder the texture tool drives (also fetched at build time) |
| bc7enc_rdo | `tools/textures/licenses/LICENSE.bc7enc_rdo` | see the file | BC7 encoder; it bundles **bc7e.ispc** (Apache-2.0, Binomial LLC) and **LodePNG** (Lode Vandevenne) |
| ISPC | `tools/textures/licenses/LICENSE.ispc.BSD-3-Clause` | BSD-3-Clause | the ISPC runtime the BC7 encoder is built with |

## Kept outside this repository

| component | where | licence |
|---|---|---|
| fefw-recomp 0.2.0 reference snapshot | `work/ref/fefw-recomp-ref-0.2.0` (git-ignored; 558 files kept because upstream may be deleted — see `UPSTREAM.md`) | **GPL-3.0** |
| Ryujinx shader translator (`Spv.Generator`, `Ryujinx.Graphics.Shader`) | staged by `third_party/fefw-recomp/tools/shaders/scripts/setup_ryujinx.ps1`, not checked in | **MIT** |
| NVIDIA Streamline (`v2.14.16`) & DLSS (`nvngx_dlss.dll`) | Not in repository or release package; optional user-confirmed direct download from NVIDIA GitHub in launcher settings (`upscalers/streamline/`) | Streamline: MIT; `nvngx_dlss.dll`: NVIDIA RTX SDKs LICENSE (see `runtime/THIRD_PARTY_NOTICES.md`) |
| AMD FidelityFX FSR prebuilt DLLs (`v2.4.0` + `v1.1.4`) | Not in repository or release package; optional user-confirmed direct download from GPUOpen GitHub in launcher settings (`upscalers/fsr3/`) | `v2.4.0` signedbin: AMD binary EULA; `v1.1.4`: MIT (see `runtime/THIRD_PARTY_NOTICES.md`) |

## Read for reference only, no code copied

| project | what |
|---|---|
| [AksharDP/xc2-recomp](https://github.com/AksharDP/xc2-recomp) | the Switch 1 recompilation, read to cross-check findings | **MIT** |

## Fetched at build time

| component | fetched by | licence | bundled copy |
|---|---|---|---|
| SDL3 | `runtime/cmake/gfx_deps.cmake` | Zlib | `licenses/LICENSE.sdl3.txt` |
| Vulkan-Headers | idem | Apache-2.0 / MIT | `licenses/ffmpeg/Vulkan-Apache-2.0.txt` |
| volk | idem | MIT | `licenses/LICENSE.volk.txt` |
| VulkanMemoryAllocator | idem | MIT | `licenses/LICENSE.vma.txt` |
| Dear ImGui (`v1.92.9b`) | idem | MIT | `licenses/LICENSE.imgui.txt` |
| zstd | idem | BSD-3-Clause | `licenses/LICENSE.zstd.txt` |
| libvpx (`1.16.0#3`, incl. `x86inc`) | `runtime/cmake/media_deps.cmake` (vcpkg) | BSD-3-Clause / ISC | `licenses/COPYING.libvpx` |
| libvorbis (`1.3.7#4`) | idem | BSD-3-Clause | `licenses/COPYING.libvorbis` |
| libogg | idem | BSD-3-Clause | `licenses/COPYING.libogg` |
| astc-encoder / bc7enc_rdo | texture transcoder step | Apache-2.0 / MIT | `third_party/fefw-recomp/tools/textures/licenses/` |
| Ryujinx / Ryubing packages | `third_party/fefw-recomp/tools/shaders/scripts/setup_ryujinx.ps1` | MIT | `licenses/LICENSE.Ryubing.MIT` |
| `xc3_lib` / `xc3_model` (`0.23.0`) | `crates/ontos/Cargo.toml` | MIT | `licenses/LICENSE.xc3_lib.MIT` |
| `glam` (`0.33.12`) | `crates/ontos/Cargo.toml` | MIT / Apache-2.0 | `licenses/LICENSE.glam.MIT` |

## External tools the build expects on the machine

The Visual Studio Build Tools / MSVC runtime, LLVM (clang-cl, llvm-lib), CMake, Ninja, the .NET SDK, the Vulkan
SDK (spirv-as / spirv-dis / spirv-val / glslc), NASM and Python are used but not redistributed here; each carries
its own licence. [nxrecomp](https://github.com/drakolordx7/nxrecomp) (GPL-3.0) is cloned into
`third_party/nxrecomp` by the user.

## Game code and assets

Not included, not licensed here. The lifted C++ that the build produces from the game's NSO modules is derived
from copyrighted code and is **not** covered by this repository's licence; do not redistribute builds.
