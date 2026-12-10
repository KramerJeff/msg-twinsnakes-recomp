#include "../host/region.h"

#include <stdio.h>
#include <string.h>

static int failures;
#define CHECK(cond) do { \
    if (!(cond)) { printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); ++failures; } \
} while (0)

static int file_has(const char* path, const char* text)
{
    char line[512];
    FILE* f = fopen(path, "r");
    int found = 0;
    if (!f) return -1;
    while (fgets(line, sizeof line, f))
        if (strstr(line, text)) found = 1;
    fclose(f);
    return found;
}

static int file_exists(const char* path)
{
    FILE* f = fopen(path, "r");
    if (!f) return 0;
    fclose(f);
    return 1;
}

static void check_against_config(const MgsRegion* r)
{
    char path[256], text[256];
    snprintf(path, sizeof path, "config/%s.toml", r->game_id);
    CHECK(file_has(path, r->main_dol_sha1) == 1);
    CHECK(file_has(path, r->rel_sha1) == 1);
    snprintf(text, sizeof text, "\"files/%s\"", r->rel_path);
    CHECK(file_has(path, text) == 1);
    snprintf(path, sizeof path, "config/symbols/%s/main.dol.symbols.txt", r->game_id);
    CHECK(file_exists(path));
    snprintf(path, sizeof path, "config/symbols/%s/%s", r->game_id, r->rel_symbols);
    CHECK(file_exists(path));
}

int main(void)
{
    const MgsRegion* pal = mgs_region_find("GGSPA4");
    const MgsRegion* us = mgs_region_find("GGSEA4");
    unsigned i;

    CHECK(pal != NULL);
    CHECK(us != NULL);
    CHECK(mgs_region_find("GALE01") == NULL);
    CHECK(mgs_region_find(NULL) == NULL);
    CHECK(mgs_region_count() == 2u);
    CHECK(mgs_region_at(0u) == pal);
    CHECK(mgs_region_at(2u) == NULL);

    if (pal) {
        CHECK(pal->ready);
        CHECK(!strcmp(pal->rel_path, "shared/mgso_pal.rel"));
        CHECK(!strcmp(pal->rel_symbols, "mgso_pal.rel.symbols.txt"));
    }
    if (us) {
        CHECK(us->ready);
        CHECK(!strcmp(us->rel_path, "shared/mgso.rel"));
        CHECK(!strcmp(us->rel_symbols, "mgso.rel.symbols.txt"));
    }

    for (i = 0u; i < mgs_region_count(); ++i)
        check_against_config(mgs_region_at(i));

    CHECK(mgs_region_runnable(pal, NULL));
    CHECK(mgs_region_runnable(pal, "0"));
    CHECK(mgs_region_runnable(us, NULL));
    CHECK(mgs_region_runnable(us, "0"));
    if (us) {   /* A release not marked ready runs only when asked to. */
        MgsRegion unfinished = *us;
        unfinished.ready = 0;
        CHECK(!mgs_region_runnable(&unfinished, NULL));
        CHECK(!mgs_region_runnable(&unfinished, ""));
        CHECK(!mgs_region_runnable(&unfinished, "0"));
        CHECK(mgs_region_runnable(&unfinished, "1"));
    }
    CHECK(!mgs_region_runnable(NULL, "1"));

    if (failures) {
        printf("%d failure(s)\n", failures);
        return 1;
    }
    printf("region ok\n");
    return 0;
}
