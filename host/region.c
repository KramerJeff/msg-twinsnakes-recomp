#include "region.h"

#include <string.h>

static const MgsRegion k_regions[] = {
    { "GGSPA4", "European release",
      "124bca49886033df5053d3be1f8748a218ddf60f",
      "99910b99144cf1c1cf7f8a2183b6ca5e595f65d4",
      "shared/mgso_pal.rel", "mgso_pal.rel.symbols.txt", 1 },
    { "GGSEA4", "North American release",
      "4864afb5eacc8dd11ad98dbf14f79053767d7a6d",
      "239b8426c412b7c58490ccc6e4b7c0c6d78a0340",
      "shared/mgso.rel", "mgso.rel.symbols.txt", 0 },
};

unsigned mgs_region_count(void)
{
    return (unsigned)(sizeof k_regions / sizeof k_regions[0]);
}

const MgsRegion* mgs_region_at(unsigned i)
{
    return i < mgs_region_count() ? &k_regions[i] : NULL;
}

int mgs_region_runnable(const MgsRegion* region, const char* allow_unfinished)
{
    if (!region) return 0;
    if (region->ready) return 1;
    return allow_unfinished && !strcmp(allow_unfinished, "1");
}

const MgsRegion* mgs_region_find(const char* game_id)
{
    unsigned i;
    if (!game_id) return NULL;
    for (i = 0u; i < mgs_region_count(); ++i)
        if (!strcmp(k_regions[i].game_id, game_id)) return &k_regions[i];
    return NULL;
}
