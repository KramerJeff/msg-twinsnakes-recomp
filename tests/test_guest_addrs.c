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

    if (failures) {
        printf("%d failure(s)\n", failures);
        return 1;
    }
    printf("guest_addrs ok: %u names in each region\n", (unsigned)MGS_G_COUNT);
    return 0;
}
