#ifndef MGS_REGION_H
#define MGS_REGION_H

typedef struct MgsRegion {
    const char* game_id;
    const char* release;
    const char* main_dol_sha1;
    const char* rel_sha1;
    const char* rel_path;
    const char* rel_symbols;
    int ready;
} MgsRegion;

const MgsRegion* mgs_region_find(const char* game_id);
unsigned mgs_region_count(void);
const MgsRegion* mgs_region_at(unsigned i);
int mgs_region_runnable(const MgsRegion* region, const char* allow_unfinished);

#endif
