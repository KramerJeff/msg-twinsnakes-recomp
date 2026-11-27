#!/usr/bin/env python3
"""Generate the SDK patch table from config/symbols/.

This is the design document's central mechanism: for each SDK function the
game calls, the runtime provides a NATIVE implementation and the translated
original is never executed. The boundary between translated and native is the
SDK's public API - documented, stable across GameCube titles, and for this
game entirely inside main.dol (see HANDOFF F9).

DolRecomp already ships the hook. With DOLRECOMP_ENABLE_REPLACEMENTS defined,
dolrecomp_call consults dolrecomp_dispatch_replacement BEFORE its own table,
so returning 1 from there means "handled natively, do not run the translated
code". Phase 1's cross-module router proved that path works.

Emits the address table plus a lookup built for the case that actually
dominates: the MISS. This is consulted once per dispatch - about 8.1 million
times a second - and almost every answer is "no", so the miss must be cheap
before the hit is.

Three layers, cheapest first:

  1. A range check. Every patch is an SDK OS, cache, DVD or time function and
     they all sit in one narrow window near the bottom of MEM1, while the
     game's own code is far above it. A subtract and an unsigned compare
     reject everything outside the window with no memory access at all.
  2. A bitmap, one bit per four-byte address across that window. Small enough
     to stay in L1, and exact rather than probabilistic.
  3. Only then the open-addressed hash.

An earlier version binary-searched the sorted table, which is eight
dependent loads for every miss; before that a linear scan. The hash version
was hand-written into the generated file and this generator was never
updated, so regenerating would have silently reverted it - which is exactly
what "generated code is never hand-edited" is there to prevent.
"""
import re, argparse, sys

# The lookup itself, emitted verbatim. Kept as one block rather than as
# string concatenation so it reads as C and can be edited as C.
LOOKUP_C = r"""
/* HOW THIS IS SEARCHED, AND WHY THE MISS IS WHAT MATTERS.
 *
 * mgs_patch_lookup is asked once per dispatch - around 8.1 million times a
 * second - and almost every answer is "no". Profiled over a heavy scene the
 * old binary search was 5.0% of ALL CPU samples, more than the entire render
 * path, because every miss walked a sorted table through several dependent
 * loads in memory nothing else keeps warm.
 *
 * So the miss is answered first and without touching memory. Every patch is
 * an SDK OS, cache, DVD or time function, and they all lie in one narrow
 * window near the bottom of MEM1 while the game's own code is far above it.
 * A subtract and an unsigned compare reject everything outside it.
 *
 * Inside the window a bitmap of one bit per four-byte address settles it
 * exactly - a few kilobytes, small enough to stay in L1, and exact rather
 * than probabilistic, so a hit is still a hit. Only then is the hash read.
 *
 * Open addressing, no allocation: address zero is not a valid patch target,
 * so it doubles as the empty marker. Guest addresses are four-byte aligned,
 * so the index takes the bits above that. */
#define PATCH_SLOT_BITS 8u
#define PATCH_SLOTS (1u << PATCH_SLOT_BITS)
#define PATCH_MASK (PATCH_SLOTS - 1u)

/* One bit per four-byte address. Sized generously against the window the
 * patches actually occupy; build_slots refuses the fast path rather than
 * miss a patch if they ever spread wider than this. */
#define PATCH_BITMAP_BYTES ((0x40000u >> 2) / 8u)

static uint32_t  s_slot_addr[PATCH_SLOTS];
static MgsSdkFn  s_slot_fn[PATCH_SLOTS];
static int       s_slots_built;
static uint32_t  s_lo, s_span;
static uint8_t   s_present[PATCH_BITMAP_BYTES];

static void build_slots(void)
{
    uint32_t i, hi;

    s_lo = s_active->table[0].address;
    hi   = s_active->table[0].address;
    for (i = 1u; i < s_active->count; ++i) {
        if (s_active->table[i].address < s_lo) s_lo = s_active->table[i].address;
        if (s_active->table[i].address > hi)   hi   = s_active->table[i].address;
    }
    s_span = hi - s_lo;

    if (s_span >= PATCH_BITMAP_BYTES * 8u * 4u) {
        /* Wider than the bitmap. Fall back to the hash for every call and
         * SAY SO: silently dropping a patch would be a correctness change
         * the next time someone adds one far from the rest. */
        fprintf(stderr, "[patch] the patch addresses span 0x%X bytes, wider "
                        "than the lookup bitmap; using the hash for every "
                        "call\n", (unsigned)s_span);
        s_span = 0xFFFFFFFFu;
    }

    for (i = 0u; i < s_active->count; ++i) {
        uint32_t h = (s_active->table[i].address >> 2) & PATCH_MASK;
        while (s_slot_addr[h]) h = (h + 1u) & PATCH_MASK;
        s_slot_addr[h] = s_active->table[i].address;
        s_slot_fn[h]   = s_active->table[i].fn;
        if (s_span != 0xFFFFFFFFu) {
            uint32_t b = (s_active->table[i].address - s_lo) >> 2;
            s_present[b >> 3] |= (uint8_t)(1u << (b & 7u));
        }
    }
    s_slots_built = 1;
}

MgsSdkFn mgs_patch_lookup(uint32_t address)
{
    uint32_t h, off;

    if (!s_slots_built) build_slots();

    off = address - s_lo;
    if (off > s_span) return 0;
    if (s_span != 0xFFFFFFFFu) {
        uint32_t b = off >> 2;
        if (!(s_present[b >> 3] & (1u << (b & 7u)))) return 0;
    }

    h = (address >> 2) & PATCH_MASK;
    for (;;) {
        uint32_t a = s_slot_addr[h];
        if (a == address) {
            /* Checked only on a HIT. A miss returns nothing either way, and
             * this walks a string when MGS_UNPATCH is set. */
            return unpatched(address) ? 0 : s_slot_fn[h];
        }
        if (!a) return 0;
        h = (h + 1u) & PATCH_MASK;
    }
}

/* FOR THE TEST, which sweeps every address in MEM1 against a linear scan of
 * the table above. The fast path is three layers of index arithmetic and
 * "it still boots" is not evidence that it agrees with the table. */
uint32_t mgs_patch_count(void) { return s_active->count; }

uint32_t mgs_patch_address_at(uint32_t i)
{
    return i < s_active->count ? s_active->table[i].address : 0u;
}

int mgs_patch_select(const char* game_id)
{
    uint32_t i;
    if (!game_id) return 0;
    for (i = 0u; i < (uint32_t)(sizeof k_regions / sizeof k_regions[0]); ++i) {
        if (strcmp(k_regions[i].id, game_id) != 0) continue;
        s_active = &k_regions[i];
        memset(s_slot_addr, 0, sizeof s_slot_addr);
        memset(s_slot_fn, 0, sizeof s_slot_fn);
        memset(s_present, 0, sizeof s_present);
        s_slots_built = 0;
        return 1;
    }
    return 0;
}

const char* mgs_patch_region(void) { return s_active->id; }
"""

def load_named(path):
    named = {}
    for line in open(path):
        m = re.match(r'^(\.\w+) 0x([0-9A-Fa-f]+) \S+ (\S+) (\S+)', line)
        if m and m.group(1) in ('.text', '.init'):
            named.setdefault(m.group(3), int(m.group(2), 16))
    return named


UNPATCHED_C = r"""/* MGS_UNPATCH=<addr>[,<addr>...]: run the TRANSLATED code
 * for these instead of our shim.
 *
 * A shim is a claim that the real code cannot run here yet,
 * and such a claim goes stale: __OSInitAudioSystem was
 * stubbed because 'the flags it waits for will never be
 * raised however carefully the registers are modelled', and
 * a later test drove that whole sequence against the model
 * with every wait passing. Withdrawing a shim to check
 * should not need a rebuild, or it will not be done. */
static int unpatched(uint32_t address)
{
    static const char* list;
    static int looked;
    const char* p;
    if (!looked) { looked = 1; list = getenv("MGS_UNPATCH"); }
    if (!list) return 0;
    for (p = list; *p; ) {
        char* end = 0;
        unsigned long v = strtoul(p, &end, 0);
        if (end == p) break;
        if ((uint32_t)v == address) return 1;
        p = (*end == ',') ? end + 1 : end;
    }
    return 0;
}

"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--region', action='append', required=True, metavar='GAMEID=SYMBOLS',
                    help='a region and its main.dol symbol map; the first is the default')
    ap.add_argument('--implemented', required=True,
                    help='file listing SDK function names the runtime implements, one per line')
    ap.add_argument('--out-c', required=True)
    ap.add_argument('--out-h', required=True)
    a = ap.parse_args()

    implemented = []
    for line in open(a.implemented):
        name = line.split('#')[0].strip()
        if name:
            implemented.append(name)

    regions = []
    for spec in a.region:
        game_id, symbols = spec.split('=', 1)
        named = load_named(symbols)
        want = sorted((named[n], n) for n in implemented if n in named)
        missing = [n for n in implemented if n not in named]
        regions.append((game_id, want, missing))

    every = [addr for _, want, _ in regions for addr, _ in want]
    lo = min(every) if every else 0
    span = (max(every) - lo) if every else 0
    declared = []
    for _, want, _ in regions:
        for _, n in want:
            if n not in declared:
                declared.append(n)

    with open(a.out_h, 'w') as f:
        f.write("/* Generated by tools/gen-patch-table.py - do not edit. */\n"
                "#ifndef MGS_PATCH_TABLE_H\n#define MGS_PATCH_TABLE_H\n\n"
                "#include <stdint.h>\n\n"
                "typedef struct CPUState CPUState;\n"
                "typedef void (*MgsSdkFn)(CPUState* ctx);\n\n"
                "/* Returns the native implementation for a guest address, or NULL. */\n"
                "MgsSdkFn mgs_patch_lookup(uint32_t address);\n\n"
                "int mgs_patch_select(const char* game_id);\n"
                "const char* mgs_patch_region(void);\n\n"
                "/* The raw table, for the test that sweeps every address in\n"
                " * MEM1 against a linear scan of it. The lookup is three\n"
                " * layers of index arithmetic and \"it still boots\" is not\n"
                " * evidence that it agrees with the table it was built from. */\n"
                "uint32_t mgs_patch_count(void);\n"
                "uint32_t mgs_patch_address_at(uint32_t i);\n\n"
                "/* THE WINDOW EVERY PATCH LIES IN, as constants, so a caller\n"
                " * can reject a miss before paying for a call. The dispatch\n"
                " * hook runs on every guest function call - some twenty\n"
                " * million a second - and almost none of them is a patch. */\n"
                f"#define MGS_PATCH_LO   0x{lo:08X}u\n"
                f"#define MGS_PATCH_SPAN 0x{span:08X}u\n\n")
        for name in declared:
            f.write(f"void mgs_{name}(CPUState* ctx);\n")
        f.write("\n#endif\n")

    with open(a.out_c, 'w') as f:
        f.write("/* Generated by tools/gen-patch-table.py - do not edit.\n"
                " *\n"
                " * Consulted on every guest call that reaches the dispatch hook, so the\n"
                " * MISS is what is optimised: see mgs_patch_lookup below.\n"
                " */\n"
                '#include "patch_table.h"\n#include <stdlib.h>\n#include <stdio.h>\n#include <string.h>\n\n'
                "typedef struct { uint32_t address; MgsSdkFn fn; } MgsPatch;\n\n")
        for game_id, want, _ in regions:
            f.write(f"static const MgsPatch k_patches_{game_id}[] = {{\n")
            for addr, name in want:
                f.write(f"    {{0x{addr:08X}u, mgs_{name}}},   /* {name} */\n")
            if not want:
                f.write("    {0u, 0},  /* C rejects a zero-sized array */\n")
            f.write("};\n\n")
        f.write("typedef struct { const char* id; const MgsPatch* table; uint32_t count; } MgsPatchRegion;\n\n"
                "static const MgsPatchRegion k_regions[] = {\n")
        for game_id, want, _ in regions:
            f.write(f"    {{\"{game_id}\", k_patches_{game_id}, {len(want)}u}},\n")
        f.write("};\n\n"
                "static const MgsPatchRegion* s_active = &k_regions[0];\n\n"
                + UNPATCHED_C + LOOKUP_C)

    for game_id, want, missing in regions:
        print(f"patch table {game_id}: {len(want)} SDK functions patched")
        if missing:
            print(f"  NOT IN THE SYMBOL MAP ({len(missing)}), so not patchable yet:")
            for n in missing[:12]:
                print(f"    {n}")
            if len(missing) > 12:
                print(f"    ... and {len(missing)-12} more")
    return 0


if __name__ == '__main__':
    sys.exit(main())
