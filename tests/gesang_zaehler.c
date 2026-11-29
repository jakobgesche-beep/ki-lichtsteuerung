// Zählt Speicher-Anforderungen und -Freigaben in EINEM Faden: dem Ton-Faden der Gesang-Simulation.
// Geladen per DYLD_INSERT_LIBRARIES in „Gesang --motor --sim“ (tests/test_gesang_echtzeit.py). Die Simulation ruft
// gesang_zaehlen(1) im Ton-Faden auf und meldet gesang_allokationen() in /api/stand. Echtzeit-Regel: Im Ton-Faden
// wird nie Speicher angefordert oder freigegeben (das kann warten müssen → Aussetzer). Erwartet: 0.
#include <malloc/malloc.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdlib.h>

static _Atomic(pthread_t) zaehl_faden = NULL;
static _Atomic long anzahl = 0;

void gesang_zaehlen(int an) { atomic_store(&zaehl_faden, an ? pthread_self() : NULL); }
long gesang_allokationen(void) { return atomic_load(&anzahl); }

static inline void zaehle(void) {
    pthread_t f = atomic_load_explicit(&zaehl_faden, memory_order_relaxed);
    if (f && pthread_equal(f, pthread_self())) atomic_fetch_add_explicit(&anzahl, 1, memory_order_relaxed);
}

#define TAUSCH(neu, alt) \
    __attribute__((used)) static struct { const void *n; const void *a; } tausch_##alt \
    __attribute__((section("__DATA,__interpose"))) = { (const void *)(unsigned long)&neu, (const void *)(unsigned long)&alt };

static void *z_malloc(size_t n) { zaehle(); return malloc(n); }
static void *z_calloc(size_t a, size_t b) { zaehle(); return calloc(a, b); }
static void *z_realloc(void *p, size_t n) { zaehle(); return realloc(p, n); }
static void z_free(void *p) { if (p) zaehle(); free(p); }
static void *z_valloc(size_t n) { zaehle(); return valloc(n); }
static void *z_aligned_alloc(size_t a, size_t n) { zaehle(); return aligned_alloc(a, n); }
static int z_posix_memalign(void **p, size_t a, size_t n) { zaehle(); return posix_memalign(p, a, n); }
static void *z_zone_malloc(malloc_zone_t *z, size_t n) { zaehle(); return malloc_zone_malloc(z, n); }
static void *z_zone_calloc(malloc_zone_t *z, size_t a, size_t b) { zaehle(); return malloc_zone_calloc(z, a, b); }
static void *z_zone_realloc(malloc_zone_t *z, void *p, size_t n) { zaehle(); return malloc_zone_realloc(z, p, n); }
static void z_zone_free(malloc_zone_t *z, void *p) { if (p) zaehle(); malloc_zone_free(z, p); }
static void *z_zone_memalign(malloc_zone_t *z, size_t a, size_t n) { zaehle(); return malloc_zone_memalign(z, a, n); }
static void *z_t_malloc(size_t n, malloc_type_id_t t) { zaehle(); return malloc_type_malloc(n, t); }
static void *z_t_calloc(size_t a, size_t b, malloc_type_id_t t) { zaehle(); return malloc_type_calloc(a, b, t); }
static void z_t_free(void *p, malloc_type_id_t t) { if (p) zaehle(); malloc_type_free(p, t); }
static void *z_t_realloc(void *p, size_t n, malloc_type_id_t t) { zaehle(); return malloc_type_realloc(p, n, t); }
static void *z_t_aligned_alloc(size_t a, size_t n, malloc_type_id_t t) { zaehle(); return malloc_type_aligned_alloc(a, n, t); }
static int z_t_posix_memalign(void **p, size_t a, size_t n, malloc_type_id_t t) { zaehle(); return malloc_type_posix_memalign(p, a, n, t); }
static void *z_t_zone_malloc(malloc_zone_t *z, size_t n, malloc_type_id_t t) { zaehle(); return malloc_type_zone_malloc(z, n, t); }
static void *z_t_zone_calloc(malloc_zone_t *z, size_t a, size_t b, malloc_type_id_t t) { zaehle(); return malloc_type_zone_calloc(z, a, b, t); }
static void z_t_zone_free(malloc_zone_t *z, void *p, malloc_type_id_t t) { if (p) zaehle(); malloc_type_zone_free(z, p, t); }
static void *z_t_zone_realloc(malloc_zone_t *z, void *p, size_t n, malloc_type_id_t t) { zaehle(); return malloc_type_zone_realloc(z, p, n, t); }
static void *z_t_zone_memalign(malloc_zone_t *z, size_t a, size_t n, malloc_type_id_t t) { zaehle(); return malloc_type_zone_memalign(z, a, n, t); }

TAUSCH(z_malloc, malloc) TAUSCH(z_calloc, calloc) TAUSCH(z_realloc, realloc) TAUSCH(z_free, free)
TAUSCH(z_valloc, valloc) TAUSCH(z_aligned_alloc, aligned_alloc) TAUSCH(z_posix_memalign, posix_memalign)
TAUSCH(z_zone_malloc, malloc_zone_malloc) TAUSCH(z_zone_calloc, malloc_zone_calloc)
TAUSCH(z_zone_realloc, malloc_zone_realloc) TAUSCH(z_zone_free, malloc_zone_free) TAUSCH(z_zone_memalign, malloc_zone_memalign)
TAUSCH(z_t_malloc, malloc_type_malloc) TAUSCH(z_t_calloc, malloc_type_calloc) TAUSCH(z_t_free, malloc_type_free)
TAUSCH(z_t_realloc, malloc_type_realloc) TAUSCH(z_t_aligned_alloc, malloc_type_aligned_alloc)
TAUSCH(z_t_posix_memalign, malloc_type_posix_memalign) TAUSCH(z_t_zone_malloc, malloc_type_zone_malloc)
TAUSCH(z_t_zone_calloc, malloc_type_zone_calloc) TAUSCH(z_t_zone_free, malloc_type_zone_free)
TAUSCH(z_t_zone_realloc, malloc_type_zone_realloc) TAUSCH(z_t_zone_memalign, malloc_type_zone_memalign)
