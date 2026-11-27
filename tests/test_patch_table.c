/* The SDK patch lookup, swept against the table it was built from.
 *
 * The lookup is not a search any more: a range check rejects most addresses
 * without touching memory, a bitmap settles the rest of the window, and only
 * then is the hash read. That is three layers of index arithmetic, each of
 * which can be wrong in a way that BOOTS - a dropped patch means the
 * translated original runs instead of our native one, which for most of
 * these is slower but correct, and would be found weeks later as a
 * divergence rather than as a crash.
 *
 * So the question asked here is not "does it find memcpy" but "does it agree
 * with the table, at every address in MEM1". A linear scan of 39 entries is
 * the oracle: obviously correct, and unusably slow in the dispatch path,
 * which is the whole reason the fast path exists.
 */
#include "os/patch_table.h"
#include <stdio.h>
#include <string.h>

static unsigned check_active(void)
{
    unsigned failures = 0;
    uint32_t i, n = mgs_patch_count();
    uint32_t a;
    unsigned long swept = 0, hits = 0;

    if (n == 0u) { printf("FAIL: the %s patch table is empty\n", mgs_patch_region()); return 1; }

    /* Every entry must be found, and be found as itself. */
    for (i = 0; i < n; ++i) {
        uint32_t addr = mgs_patch_address_at(i);
        if (!mgs_patch_lookup(addr)) {
            printf("FAIL: patch %u at 0x%08X is in the table and was not "
                   "found\n", i, addr);
            ++failures;
        }
    }

    /* AND NOTHING ELSE IS FOUND. Every four-byte address in MEM1, compared
     * against the linear scan. 6.3 million lookups; it takes well under a
     * second and it is the only way to show the bitmap and the range check
     * do not answer for an address that is not theirs. */
    for (a = 0x80000000u; a < 0x81800000u; a += 4u) {
        int expect = 0;
        const void* got = (const void*)mgs_patch_lookup(a);
        for (i = 0; i < n; ++i)
            if (mgs_patch_address_at(i) == a) { expect = 1; break; }
        ++swept;
        if (expect) ++hits;
        if (expect != (got != 0)) {
            printf("FAIL: 0x%08X: the table says %s, the lookup says %s\n",
                   a, expect ? "patched" : "not patched",
                   got ? "patched" : "not patched");
            if (++failures > 8u) { printf("  (stopping)\n"); break; }
        }
    }

    /* The caller rejects anything outside [LO, LO+SPAN] without asking,
     * so a patch outside that window would silently never run. */
    for (i = 0; i < n; ++i) {
        uint32_t addr = mgs_patch_address_at(i);
        if (addr - MGS_PATCH_LO > MGS_PATCH_SPAN) {
            printf("FAIL: patch 0x%08X lies outside the emitted window "
                   "0x%08X+0x%X\n", addr, MGS_PATCH_LO, MGS_PATCH_SPAN);
            ++failures;
        }
    }

    printf("patch table %s: swept %lu addresses, %lu patched, %u entries\n",
           mgs_patch_region(), swept, hits, n);
    return failures;
}

static uint32_t addresses(uint32_t* out, uint32_t max)
{
    uint32_t i, n = mgs_patch_count();
    for (i = 0; i < n && i < max; ++i) out[i] = mgs_patch_address_at(i);
    return i;
}

int main(void)
{
    static uint32_t pal[1024];
    unsigned failures = 0;
    uint32_t i, j, pal_n, moved = 0u;

    if (strcmp(mgs_patch_region(), "GGSPA4") != 0) {
        printf("FAIL: the default table is %s, not GGSPA4\n", mgs_patch_region());
        ++failures;
    }
    failures += check_active();
    pal_n = addresses(pal, 1024u);
    if (!mgs_patch_lookup(0x8001D098u)) {
        printf("FAIL: PAL DCFlushRange at 0x8001D098 is not patched\n");
        ++failures;
    }

    if (!mgs_patch_select("GGSEA4") || strcmp(mgs_patch_region(), "GGSEA4") != 0) {
        printf("FAIL: GGSEA4 could not be selected\n");
        return 1;
    }
    failures += check_active();
    if (mgs_patch_lookup(0x8001D098u)) {
        printf("FAIL: the US table answers at PAL's DCFlushRange address\n");
        ++failures;
    }
    for (i = 0; i < mgs_patch_count(); ++i) {
        uint32_t a = mgs_patch_address_at(i);
        int shared = 0;
        for (j = 0; j < pal_n; ++j)
            if (pal[j] == a) { shared = 1; break; }
        if (!shared) ++moved;
    }
    if (moved == 0u) {
        printf("FAIL: every US patch address is also a PAL one\n");
        ++failures;
    }

    if (mgs_patch_select("GALE01") || strcmp(mgs_patch_region(), "GGSEA4") != 0) {
        printf("FAIL: an unknown game ID changed the table\n");
        ++failures;
    }
    if (!mgs_patch_select("GGSPA4") || !mgs_patch_lookup(0x8001D098u)) {
        printf("FAIL: switching back to GGSPA4 lost DCFlushRange\n");
        ++failures;
    }

    printf(failures ? "patch_table: FAILED\n" : "patch_table: ok\n");
    return failures ? 1 : 0;
}
