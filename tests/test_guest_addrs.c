#include "os/guest_addrs.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int failures;
#define CHECK(cond) do { \
    if (!(cond)) { printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); ++failures; } \
} while (0)

static uint32_t map_address(const char* game_id, const char* name)
{
    char path[256], line[512], sec[32], addr[32], size[32], sym[256];
    FILE* f;
    uint32_t found = 0u;
    snprintf(path, sizeof path, "config/symbols/%s/main.dol.symbols.txt", game_id);
    f = fopen(path, "r");
    if (!f) return 0u;
    while (fgets(line, sizeof line, f)) {
        if (sscanf(line, "%31s %31s %31s %255s", sec, addr, size, sym) != 4) continue;
        if (strcmp(sec, ".text") && strcmp(sec, ".init")) continue;
        if (!strcmp(sym, name)) { found = (uint32_t)strtoul(addr, NULL, 16); break; }
    }
    fclose(f);
    if (found) return found;
    snprintf(path, sizeof path, "config/symbols/%s/host-addresses.txt", game_id);
    f = fopen(path, "r");
    if (!f) return 0u;
    while (fgets(line, sizeof line, f)) {
        if (line[0] == '#') continue;
        if (sscanf(line, "%255s %31s", sym, addr) != 2) continue;
        if (!strcmp(sym, name)) { found = (uint32_t)strtoul(addr, NULL, 16); break; }
    }
    fclose(f);
    return found;
}

static void check_region(const char* game_id)
{
    unsigned i;
    CHECK(mgs_guest_select(game_id));
    CHECK(!strcmp(mgs_guest_region(), game_id));
    for (i = 0u; i < MGS_G_COUNT; ++i) {
        uint32_t want = map_address(game_id, mgs_guest_name(i));
        if (mgs_guest_addr[i] == 0u || mgs_guest_addr[i] != want) {
            printf("FAIL %s %s: table 0x%08X, map 0x%08X\n", game_id,
                   mgs_guest_name(i), mgs_guest_addr[i], want);
            ++failures;
        }
    }
}

int main(void)
{
    CHECK(MGS_G_COUNT > 0u);
    CHECK(!strcmp(mgs_guest_region(), "GGSPA4"));
    CHECK(MGS_GUEST(OSLink) == 0x80020AD8u);
    CHECK(MGS_GUEST(memset) == 0x800050B4u);

    check_region("GGSPA4");
    check_region("GGSEA4");
    CHECK(MGS_GUEST(OSLink) == 0x8002148Cu);
    CHECK(MGS_GUEST(__OSDispatchInterrupt) == 0x80020B58u);

    CHECK(!mgs_guest_select("GALE01"));
    CHECK(!mgs_guest_select(NULL));
    CHECK(!strcmp(mgs_guest_region(), "GGSEA4"));

    CHECK(mgs_guest_select("GGSPA4"));
    CHECK(MGS_GUEST(OSLink) == 0x80020AD8u);
    CHECK(MGS_GUEST(OSDisableScheduler) == 0x80022FF4u);
    CHECK(MGS_GUEST(__AXPB) == 0x801F5E00u);
    CHECK(MGS_GUEST(dol_text_end) == 0x80062050u);

    CHECK(mgs_guest_select("GGSEA4"));
    CHECK(MGS_GUEST(OSDisableScheduler) == 0x800239A8u);
    CHECK(MGS_GUEST(__DSP_curr_task) == 0x8027E3D4u);
    CHECK(MGS_GUEST(dol_text_end) == 0x80062240u);

    /* The engine's addresses: PAL is each literal the host used before,
     * US what was read from the US engine's code. */
    CHECK(mgs_guest_select("GGSPA4"));
    CHECK(MGS_GUEST(engine_bss_heap_table) == 0x24AD8u);
    CHECK(MGS_GUEST(engine_bss_task_table) == 0x23708u);
    CHECK(MGS_GUEST(engine_bss_task_mask) == 0x23A38u);
    CHECK(MGS_GUEST(engine_bss_pool_array) == 0x55BF4u);
    CHECK(MGS_GUEST(engine_bss_movie_ctx) == 0x55EA4u);
    CHECK(MGS_GUEST(engine_bss_movie_node) == 0x55EA8u);
    CHECK(MGS_GUEST(engine_main_loop) == 0x7F008174u);
    CHECK(MGS_GUEST(engine_task_run_all) == 0x7F0FBA38u);
    CHECK(MGS_GUEST(engine_event_post) == 0x7F0FD204u);
    CHECK(MGS_GUEST(engine_huft_result) == 0x7F0F95CCu);
    CHECK(MGS_GUEST(engine_huft_loop) == 0x7F0F9400u);
    CHECK(mgs_guest_select("GGSEA4"));
    CHECK(MGS_GUEST(engine_bss_heap_table) == 0x5FE38u);
    CHECK(MGS_GUEST(engine_bss_task_mask) == 0x5ED98u);
    CHECK(MGS_GUEST(engine_task_run_all) == 0x7F3C7CC8u);
    CHECK(MGS_GUEST(engine_huft_loop) == 0x7F2F2BBCu);

    CHECK(MGS_GUEST_FOR(GGSPA4, __OSSaveFPUContext) == 0x8001D7C8u);
    CHECK(MGS_GUEST_FOR(GGSEA4, OSLink) == 0x8002148Cu);
    CHECK(MGS_GUEST_FOR(GGSEA4, rel_text_size) == 0x00454958u);

    if (failures) {
        printf("%d failure(s)\n", failures);
        return 1;
    }
    printf("guest_addrs ok: %u names in each region\n", (unsigned)MGS_G_COUNT);
    return 0;
}
