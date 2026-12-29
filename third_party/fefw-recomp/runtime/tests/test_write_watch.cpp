// SPDX-License-Identifier: GPL-3.0-or-later
// S38: page write tracking (include/nxrt/write_watch.h).
#include <windows.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

#include "nxrt/abi.h"
#include "nxrt/kernel.h"
#include "nxrt/memory.h"
#include "nxrt/svc.h"
#include "nxrt/write_watch.h"
#include "test_framework.h"

NXTEST_GROUP(write_watch)

namespace nxrt {
void svc_memory_reset_for_tests();
}

namespace {

namespace mem = nxrt::mem;
namespace ww = nxrt::mem::ww;
constexpr uint64_t kPg = 4096;
constexpr uint64_t kHeap = 64ull << 20;
constexpr uint64_t kPages = 64;

DWORD prot_of(uint64_t addr) {
    MEMORY_BASIC_INFORMATION mbi{};
    VirtualQuery(reinterpret_cast<void*>(addr), &mbi, sizeof mbi);
    return mbi.Protect & 0xff;
}

// A fresh heap with kPages committed pages at offset 0 and a region over them.
ww::Region* setup() {
    mem::shutdown();
    if (!mem::init() || !mem::heap_create(kHeap) || !mem::heap_commit(0, kPages * kPg)) return nullptr;
    return ww::region_create(mem::kHeapBase, kPages * kPg);
}

void teardown(ww::Region* r) {
    ww::region_destroy(r);
    mem::shutdown();
}

}  // namespace

NXTEST(arm_then_write_releases_the_page) {
    ww::Region* r = setup();
    REQUIRE(r != nullptr);
    CHECK_EQ(ww::region_pages(r), kPages);
    CHECK(ww::arm(r, 2, 4));
    CHECK(ww::all_valid(r, 2, 4));
    CHECK_EQ(prot_of(mem::kHeapBase + 3 * kPg), static_cast<DWORD>(PAGE_READONLY));
    std::vector<uint64_t> w;
    ww::take_written(r, w);
    CHECK(w.empty());
    const uint64_t before = ww::faults();
    *reinterpret_cast<volatile uint32_t*>(mem::kHeapBase + 3 * kPg + 8) = 0x1234;   // faults once, then goes through
    CHECK_EQ(*reinterpret_cast<volatile uint32_t*>(mem::kHeapBase + 3 * kPg + 8), 0x1234u);
    CHECK_EQ(ww::faults(), before + 1);
    CHECK(!ww::page_valid(r, 3));
    CHECK(ww::page_valid(r, 2) && ww::page_valid(r, 4) && ww::page_valid(r, 5));
    CHECK_EQ(prot_of(mem::kHeapBase + 3 * kPg), static_cast<DWORD>(PAGE_READWRITE));
    ww::take_written(r, w);
    CHECK(w.size() == 1 && w[0] == 3);
    ww::invalidate(r, 4, 1);                                  // the owner wrote it (GPU): not valid, still read-only
    CHECK(!ww::page_valid(r, 4));
    CHECK_EQ(prot_of(mem::kHeapBase + 4 * kPg), static_cast<DWORD>(PAGE_READONLY));
    CHECK(ww::arm(r, 2, 4));                                  // re-arming a mix of armed and released pages
    CHECK(ww::all_valid(r, 2, 4));
    teardown(r);
}

NXTEST(destroy_makes_pages_writable) {
    ww::Region* r = setup();
    REQUIRE(r != nullptr);
    CHECK(ww::arm(r, 0, kPages));
    ww::region_destroy(r);
    CHECK_EQ(prot_of(mem::kHeapBase), static_cast<DWORD>(PAGE_READWRITE));
    *reinterpret_cast<volatile uint32_t*>(mem::kHeapBase + 10 * kPg) = 7;      // no region: a plain write
    mem::shutdown();
}

NXTEST(file_read_into_armed_pages) {
    ww::Region* r = setup();
    REQUIRE(r != nullptr);
    char tmp[MAX_PATH], path[MAX_PATH];
    GetTempPathA(MAX_PATH, tmp);
    GetTempFileNameA(tmp, "nww", 0, path);
    std::vector<uint8_t> data(3 * kPg);
    for (size_t i = 0; i < data.size(); ++i) data[i] = static_cast<uint8_t>(i * 7);
    FILE* f = std::fopen(path, "wb");
    REQUIRE(f != nullptr);
    std::fwrite(data.data(), 1, data.size(), f);
    std::fclose(f);
    HANDLE h = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, FILE_FLAG_NO_BUFFERING * 0, nullptr);
    REQUIRE(h != INVALID_HANDLE_VALUE);
    uint8_t* dst = reinterpret_cast<uint8_t*>(mem::kHeapBase + 8 * kPg);
    CHECK(ww::arm(r, 8, 3));
    DWORD got = 0;
    SetFilePointer(h, 0, nullptr, FILE_BEGIN);
    CHECK(!ReadFile(h, dst, static_cast<DWORD>(data.size()), &got, nullptr));   // what the scope is for: the kernel cannot write read-only pages
    {
        const ww::OsWriteScope ws(dst, data.size());
        CHECK(!ww::arm(r, 8, 3));                              // no arming while the read is in progress
        SetFilePointer(h, 0, nullptr, FILE_BEGIN);
        CHECK(ReadFile(h, dst, static_cast<DWORD>(data.size()), &got, nullptr) && got == data.size());
    }
    CHECK(std::memcmp(dst, data.data(), data.size()) == 0);
    CHECK(!ww::page_valid(r, 8));
    CHECK(ww::arm(r, 8, 3));                                   // the scope ended
    CloseHandle(h);
    DeleteFileA(path);
    teardown(r);
}

NXTEST(memory_module_changes_are_respected) {
    ww::Region* r = setup();
    REQUIRE(r != nullptr);
    CHECK(ww::arm(r, 20, 2));
    CHECK(mem::protect(mem::kHeapBase + 20 * kPg, kPg, mem::Prot::R));   // the guest's own protection wins over the tracker's
    CHECK(!ww::page_valid(r, 20));
    CHECK(ww::page_valid(r, 21));
    CHECK_EQ(prot_of(mem::kHeapBase + 20 * kPg), static_cast<DWORD>(PAGE_READONLY));
    CHECK(!ww::arm(r, 20, 1));                                 // a page the guest made read-only is not armed
    CHECK(mem::protect(mem::kHeapBase + 20 * kPg, kPg, mem::Prot::RW));
    CHECK(ww::arm(r, 20, 1));
    CHECK(mem::heap_alias(0x10000, 0x10000) != 0);             // pages 16..31 get a second view: banned
    CHECK(ww::page_banned(r, 20));
    CHECK(!ww::page_valid(r, 20) && !ww::page_valid(r, 21));
    CHECK(!ww::arm(r, 16, 1));
    CHECK_EQ(prot_of(mem::kHeapBase + 21 * kPg), static_cast<DWORD>(PAGE_READWRITE));
    CHECK(ww::arm(r, 2, 1));                                   // pages outside the alias still work
    teardown(r);
}

NXTEST(writer_thread_while_arming) {
    ww::Region* r = setup();
    REQUIRE(r != nullptr);
    std::atomic<bool> stop{false};
    std::atomic<uint64_t> writes{0};
    std::thread t([&] {
        uint32_t n = 0;
        while (!stop.load()) {
            for (uint64_t p = 0; p < 16; ++p) *reinterpret_cast<volatile uint32_t*>(mem::kHeapBase + p * kPg + (n % 1024) * 4) = n;
            ++n;
            writes.fetch_add(16);
        }
    });
    int armed = 0;
    for (int i = 0; i < 3000; ++i)
        armed += ww::arm(r, static_cast<uint64_t>(i % 13), 4) ? 1 : 0;
    for (int i = 0; i < 5000 && writes.load() == 0; ++i) Sleep(1);     // the writer may start late on a loaded machine
    stop.store(true);
    t.join();
    CHECK(armed > 0);
    CHECK(writes.load() > 0);
    // Invariant: a valid page is read-only; a page that is not armed is writable.
    for (uint64_t p = 0; p < 20; ++p) {
        const DWORD pr = prot_of(mem::kHeapBase + p * kPg);
        if (ww::page_valid(r, p)) CHECK_EQ(pr, static_cast<DWORD>(PAGE_READONLY));
        CHECK(pr == PAGE_READONLY || pr == PAGE_READWRITE);
    }
    for (uint64_t p = 0; p < 16; ++p) *reinterpret_cast<volatile uint32_t*>(mem::kHeapBase + p * kPg) = 1;   // every page still writable through faults
    for (uint64_t p = 0; p < 16; ++p) CHECK(!ww::page_valid(r, p));
    teardown(r);
}

namespace {

// The store sits in a non-inlined callee: clang-cl's SEH only models faults at call sites (see test_memory.cpp).
__declspec(noinline) void store_word(uint64_t addr) { *reinterpret_cast<volatile uint32_t*>(addr) = 0x55aa; }

// A write that may fault; true when the fault went past the tracker to the caller's own handler. (SEH needs a function without destructors.)
__declspec(noinline) bool write_passes_or_faults(uint64_t addr) {
    __try {
        store_word(addr);
        return false;
    } __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {
        return true;
    }
}

}  // namespace

NXTEST(foreign_fault_passes_on_at_once) {
    ww::Region* r = setup();
    REQUIRE(r != nullptr);
    DWORD was = 0;
    REQUIRE(VirtualProtect(reinterpret_cast<void*>(mem::kHeapBase + 30 * kPg), kPg, PAGE_READONLY, &was));   // inside the region, not armed by us
    const uint64_t faults0 = ww::faults(), waits0 = ww::fault_waits();
    CHECK(write_passes_or_faults(mem::kHeapBase + 30 * kPg + 16));          // nobody is releasing: not ours, no waiting
    CHECK(write_passes_or_faults(mem::kHeapBase + 30 * kPg + 32));
    CHECK_EQ(ww::fault_waits(), waits0);
    CHECK_EQ(ww::faults(), faults0);
    CHECK_EQ(prot_of(mem::kHeapBase + 30 * kPg), static_cast<DWORD>(PAGE_READONLY));
    // an armed page next to it is still handled
    CHECK(ww::arm(r, 31, 1));
    CHECK(!write_passes_or_faults(mem::kHeapBase + 31 * kPg));
    CHECK_EQ(ww::faults(), faults0 + 1);
    // after a release has finished, a second fault on the same page (a late writer) finds it writable and goes on without waiting
    CHECK(!write_passes_or_faults(mem::kHeapBase + 31 * kPg + 4));
    teardown(r);
}

NXTEST(writers_race_for_the_same_armed_pages) {
    ww::Region* r = setup();
    REQUIRE(r != nullptr);
    std::atomic<bool> stop{false};
    std::atomic<int> failed{0};
    std::vector<std::thread> ts;
    for (int t = 0; t < 4; ++t)
        ts.emplace_back([&, t] {
            uint32_t n = static_cast<uint32_t>(t);
            while (!stop.load()) {
                for (uint64_t p = 0; p < 8; ++p)
                    if (write_passes_or_faults(mem::kHeapBase + p * kPg + (n % 1024) * 4)) failed.fetch_add(1);   // a fault the tracker did not handle
                ++n;
            }
        });
    // keep arming until the writers have really raced the arms (they start late on a loaded machine): at least 3000 arms and 20000 faults, or 5 s
    const uint64_t faults0 = ww::faults();
    const auto t0 = std::chrono::steady_clock::now();
    for (int i = 0; i < 3000 || (ww::faults() - faults0 < 20000 && std::chrono::steady_clock::now() - t0 < std::chrono::seconds(5)); ++i) ww::arm(r, 0, 8);
    stop.store(true);
    for (auto& t : ts) t.join();
    CHECK_EQ(failed.load(), 0);
    CHECK(ww::faults() > faults0);
    teardown(r);
}

NXTEST(vamm_overlapping_regions_gap_poll_does_not_steal_writes) {
    // Regression for overlapping VAMM regions alive at the same time (e.g. a coarse pool spanning a
    // gap that contains a second live region). Polling region A across its unarmed gap must never
    // reset and swallow dirty writes belonging to region B, in either poll order or after remap.
    constexpr uint64_t kGran = 65536;
    constexpr uint64_t kSpan = 8 * kGran;  // 512 KiB = 128 pages
    const uint64_t addr = mem::kAliasBase + 0x800000ull;

    auto svc_map = [&](uint32_t num) -> uint64_t {
        ::Ctx c{};
        c.x[0] = addr;
        c.x[1] = kSpan;
        nxrt::svc_dispatch(&c, num);
        return c.x[0];
    };

    mem::shutdown();
    REQUIRE(mem::init());
    nxrt::svc_init();
    nxrt::kernel::handles_reset();
    nxrt::svc_memory_reset_for_tests();

    for (int cycle = 0; cycle < 2; ++cycle) {
        REQUIRE(svc_map(0x2Cu) == 0ull);  // MapPhysicalMemory
        ww::set_capture_owns_vamm(true);

        ww::Region* a = ww::region_create(addr, kSpan);
        ww::Region* b = ww::region_create(addr + 3 * kGran, kGran);
        REQUIRE(a != nullptr);
        REQUIRE(b != nullptr);
        REQUIRE(ww::arm(a, 0, 1));
        REQUIRE(ww::arm(a, 127, 1));
        REQUIRE(ww::arm(b, 0, 16));

        for (int rev = 0; rev < 2; ++rev) {
            int misses = 0;
            for (int t = 0; t < 16; ++t) {
                std::vector<uint64_t> xa, xb;
                *reinterpret_cast<volatile uint32_t*>(addr + 3 * kGran + kPg) = static_cast<uint32_t>(t + 1);
                if (rev) ww::capture_poll(b, xb);
                ww::capture_poll(a, xa);
                if (!rev) ww::capture_poll(b, xb);
                if (!xa.empty() || xb.size() != 1 || xb[0] != 1) ++misses;
            }
            CHECK_EQ(misses, 0);
        }

        // Simultaneous writes to A's endpoints and B's interior page: both regions see only their own armed pages.
        {
            std::vector<uint64_t> xa, xb;
            *reinterpret_cast<volatile uint32_t*>(addr) = 0xA0u;
            *reinterpret_cast<volatile uint32_t*>(addr + 127 * kPg) = 0xA7u;
            *reinterpret_cast<volatile uint32_t*>(addr + 3 * kGran + 2 * kPg) = 0xB2u;
            ww::capture_poll(a, xa);
            ww::capture_poll(b, xb);
            std::sort(xa.begin(), xa.end());
            CHECK_EQ(xa.size(), 2u);
            if (xa.size() == 2u) {
                CHECK_EQ(xa[0], 0ull);
                CHECK_EQ(xa[1], 127ull);
            }
            CHECK_EQ(xb.size(), 1u);
            if (xb.size() == 1u) CHECK_EQ(xb[0], 2ull);
        }

        ww::region_destroy(b);
        ww::region_destroy(a);
        ww::set_capture_owns_vamm(false);
        REQUIRE(svc_map(0x2Du) == 0ull);  // UnmapPhysicalMemory
    }

    nxrt::svc_memory_reset_for_tests();
    mem::shutdown();
}

NXTEST(vamm_partial_unmap_remap_preserves_neighbors_and_tracks_forgot) {
    // Partial unmap/remap across 64 KiB VAMM granules must forget only the unmapped granule,
    // keep neighbouring granules and adjacent regions reporting dirty writes, and resume cleanly after remap.
    constexpr uint64_t kGran = 65536;
    constexpr uint64_t kSpan = 4 * kGran;  // 256 KiB = 64 pages
    const uint64_t addr = mem::kAliasBase + 0x900000ull;

    auto svc_phys = [&](uint32_t num, uint64_t a, uint64_t sz) -> uint64_t {
        ::Ctx c{};
        c.x[0] = a;
        c.x[1] = sz;
        nxrt::svc_dispatch(&c, num);
        return c.x[0];
    };

    mem::shutdown();
    REQUIRE(mem::init());
    nxrt::svc_init();
    nxrt::kernel::handles_reset();
    nxrt::svc_memory_reset_for_tests();

    REQUIRE(svc_phys(0x2Cu, addr, kSpan) == 0ull);  // MapPhysicalMemory
    ww::set_capture_owns_vamm(true);

    ww::Region* full = ww::region_create(addr, kSpan);
    ww::Region* right = ww::region_create(addr + 2 * kGran, 2 * kGran);
    REQUIRE(full != nullptr);
    REQUIRE(right != nullptr);
    REQUIRE(ww::region_is_vamm(full));
    REQUIRE(ww::region_is_vamm(right));

    // Arm pages across granules 0, 1 in `full` and granules 2, 3 in `right`.
    REQUIRE(ww::arm(full, 0, 4));
    REQUIRE(ww::arm(full, 16, 4));
    REQUIRE(ww::arm(right, 0, 4));   // granule 2
    REQUIRE(ww::arm(right, 16, 4));  // granule 3

    uint64_t forgot = 0, poll_fail = 0;
    ww::capture_stats(&forgot, &poll_fail);  // reset counters

    // Unmap only granule 1 (pages 16..31 of `full`).
    REQUIRE(svc_phys(0x2Du, addr + kGran, kGran) == 0ull);  // UnmapPhysicalMemory
    ww::capture_stats(&forgot, &poll_fail);
    CHECK(forgot >= 4ull);
    CHECK(!ww::page_valid(full, 16));
    CHECK(ww::all_valid(full, 0, 4));
    CHECK(ww::all_valid(right, 0, 4));
    CHECK(ww::all_valid(right, 16, 4));

    // Neighbouring granules in both regions must still report dirty writes cleanly.
    *reinterpret_cast<volatile uint32_t*>(addr + 1 * kPg) = 0x1111u;
    *reinterpret_cast<volatile uint32_t*>(addr + 2 * kGran + 2 * kPg) = 0x2222u;
    *reinterpret_cast<volatile uint32_t*>(addr + 3 * kGran + 3 * kPg) = 0x3333u;
    std::vector<uint64_t> xf, xr;
    ww::capture_poll(full, xf);
    ww::capture_poll(right, xr);
    std::sort(xf.begin(), xf.end());
    std::sort(xr.begin(), xr.end());
    CHECK_EQ(xf.size(), 1u);
    if (xf.size() == 1u) CHECK_EQ(xf[0], 1ull);
    CHECK_EQ(xr.size(), 2u);
    if (xr.size() == 2u) {
        CHECK_EQ(xr[0], 2ull);
        CHECK_EQ(xr[1], 19ull);
    }

    // Remap granule 1, re-arm it, and confirm writes are tracked again without disturbing neighbours.
    REQUIRE(svc_phys(0x2Cu, addr + kGran, kGran) == 0ull);
    REQUIRE(ww::arm(full, 16, 4));
    *reinterpret_cast<volatile uint32_t*>(addr + kGran + 2 * kPg) = 0x4444u;
    xf.clear();
    xr.clear();
    ww::capture_poll(full, xf);
    ww::capture_poll(right, xr);
    CHECK_EQ(xf.size(), 1u);
    if (xf.size() == 1u) CHECK_EQ(xf[0], 18ull);
    CHECK(xr.empty());

    ww::region_destroy(right);
    ww::region_destroy(full);
    ww::set_capture_owns_vamm(false);
    REQUIRE(svc_phys(0x2Du, addr, kSpan) == 0ull);
    nxrt::svc_memory_reset_for_tests();
    mem::shutdown();
}

NXTEST(vamm_concurrent_writer_and_capture_poll_no_missed_final_writes) {
    // Concurrent CPU writes across multiple 64 KiB VAMM granules while capture_poll runs repeatedly.
    constexpr uint64_t kGran = 65536;
    constexpr uint64_t kSpan = 4 * kGran;  // 64 pages
    constexpr uint64_t kTotalPages = kSpan / kPg;
    const uint64_t addr = mem::kAliasBase + 0xA00000ull;

    auto svc_phys = [&](uint32_t num, uint64_t a, uint64_t sz) -> uint64_t {
        ::Ctx c{};
        c.x[0] = a;
        c.x[1] = sz;
        nxrt::svc_dispatch(&c, num);
        return c.x[0];
    };

    mem::shutdown();
    REQUIRE(mem::init());
    nxrt::svc_init();
    nxrt::kernel::handles_reset();
    nxrt::svc_memory_reset_for_tests();

    REQUIRE(svc_phys(0x2Cu, addr, kSpan) == 0ull);
    ww::set_capture_owns_vamm(true);

    ww::Region* r = ww::region_create(addr, kSpan);
    REQUIRE(r != nullptr);
    REQUIRE(ww::arm(r, 0, kTotalPages));

    std::atomic<bool> stop{false};
    std::atomic<uint64_t> writer_iters{0};
    std::thread writer([&] {
        uint32_t v = 1;
        while (!stop.load(std::memory_order_relaxed)) {
            for (uint64_t p = 0; p < kTotalPages; ++p)
                *reinterpret_cast<volatile uint32_t*>(addr + p * kPg + ((v + p) % 1024) * 4) = v;
            ++v;
            writer_iters.fetch_add(1, std::memory_order_relaxed);
        }
    });

    uint64_t total_reported = 0;
    bool out_of_range = false;
    std::vector<uint64_t> batch;
    const auto t0 = std::chrono::steady_clock::now();
    for (int i = 0; i < 200 || (writer_iters.load(std::memory_order_relaxed) < 20 &&
                                std::chrono::steady_clock::now() - t0 < std::chrono::seconds(3)); ++i) {
        batch.clear();
        ww::capture_poll(r, batch);
        for (uint64_t pg : batch) {
            if (pg >= kTotalPages) out_of_range = true;
        }
        total_reported += batch.size();
    }
    stop.store(true, std::memory_order_relaxed);
    writer.join();

    CHECK(!out_of_range);
    CHECK(writer_iters.load() > 0);
    CHECK(total_reported > 0);

    // Drain any in-flight dirty bits, then write every even page and verify zero misses.
    batch.clear();
    ww::capture_poll(r, batch);
    for (uint64_t p = 0; p < kTotalPages; p += 2)
        *reinterpret_cast<volatile uint32_t*>(addr + p * kPg) = 0xCAFE0000u + static_cast<uint32_t>(p);
    batch.clear();
    ww::capture_poll(r, batch);
    std::sort(batch.begin(), batch.end());
    batch.erase(std::unique(batch.begin(), batch.end()), batch.end());
    CHECK_EQ(batch.size(), kTotalPages / 2);
    for (size_t i = 0; i < batch.size() && i < kTotalPages / 2; ++i)
        CHECK_EQ(batch[i], static_cast<uint64_t>(i * 2));
    CHECK(ww::all_valid(r, 0, kTotalPages));

    ww::region_destroy(r);
    ww::set_capture_owns_vamm(false);
    REQUIRE(svc_phys(0x2Du, addr, kSpan) == 0ull);
    nxrt::svc_memory_reset_for_tests();
    mem::shutdown();
}
