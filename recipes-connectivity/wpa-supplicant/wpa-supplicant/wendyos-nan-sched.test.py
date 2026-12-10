#!/usr/bin/env python3
"""Run the actual NAN schedule map control path against a counting driver stub.

Usage: python3 wendyos-nan-sched.test.py /path/to/patched/wpa_supplicant-2.12
Requires a C compiler; uses AddressSanitizer when the compiler supports it.
Covers when NAN_SCHED_CONFIG_MAP reaches the driver: unchanged schedules,
keep_active, CDW flags, failed deferred updates and NAN stop.
No hardware is accessed.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def block_end(source, start):
    """Index just past the brace block opening at or after start."""
    pos = source.index('{', start)
    depth = 0
    quote = None
    while True:
        char = source[pos]
        if quote:
            if char == '\\':
                pos += 1
            elif char == quote:
                quote = None
        elif char in '"\'':
            quote = char
        elif source.startswith('/*', pos):
            pos = source.index('*/', pos) + 1
        elif char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if not depth:
                return pos + 1
        pos += 1


def function(source, name):
    """The definition of name, skipping any forward declaration."""
    pattern = r'^(?:static )?(?:const )?(?:void|bool|int|char|struct \w+) ?\*? ?' + name + r'\('
    for match in re.finditer(pattern, source, re.M):
        body = source.index('{', match.end())
        if ';' not in source[match.end():body]:
            return source[match.start():block_end(source, body)]
    raise ValueError(f'missing function {name}')


def struct(source, name):
    start = source.index(f'struct {name} {{')
    return source[start:block_end(source, start)] + ';'


def define(source, name):
    match = re.search(r'^#define ' + name + r'\s.*$', source, re.M)
    if not match:
        raise ValueError(f'missing define {name}')
    return match.group(0)


HARNESS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define BIT(x) (1U << (x))
#define MSG_DEBUG 0
#define MSG_INFO 1
#define wpa_printf(...) ((void) 0)
#define os_memset memset
#define os_memcpy memcpy
#define os_memcmp memcmp
#define os_strncmp strncmp
#define os_strcmp strcmp
#define os_strchr strchr
#define os_calloc calloc
#define os_free free
static void *os_zalloc(size_t len) { return calloc(1, len); }

/* Minimal wpabuf; live_bufs catches leaks even without a sanitizer. */
struct wpabuf { size_t used; u8 *buf; };
static int live_bufs;
static struct wpabuf *wpabuf_alloc(size_t len)
{
    struct wpabuf *b = calloc(1, sizeof(*b));
    assert(b);
    b->buf = calloc(1, len ? len : 1);
    assert(b->buf);
    live_bufs++;
    return b;
}
static void wpabuf_free(struct wpabuf *b)
{
    if (!b)
        return;
    free(b->buf);
    free(b);
    live_bufs--;
}
static size_t wpabuf_len(const struct wpabuf *b) { return b->used; }
static const void *wpabuf_head(const struct wpabuf *b) { return b->buf; }
static struct wpabuf *wpabuf_parse_bin(const char *hex)
{
    size_t len = strlen(hex);
    struct wpabuf *b;
    if (len % 2)
        return NULL;
    b = wpabuf_alloc(len / 2);
    for (size_t i = 0; i < len / 2; i++) {
        unsigned int byte;
        if (sscanf(hex + 2 * i, "%2x", &byte) != 1) {
            wpabuf_free(b);
            return NULL;
        }
        b->buf[i] = byte;
    }
    b->used = len / 2;
    return b;
}

#include "utils.inc"
#include "types.inc"

struct nan_data { int unused; };
struct nan_de { int unused; };
struct nan_chan_entry { u8 raw[6]; };
struct nan_sched_chan { int freq; int center_freq1; int center_freq2; int bandwidth; };
struct nan_chan_schedule { int unused; };
struct nan_schedule { u32 map_ids_bitmap; u8 n_chans; struct nan_chan_schedule chans[4]; };
struct nan_capa { u8 num_radios; u8 sched_chans; u8 slot_duration; u16 schedule_period; u8 num_antennas; };
union wpa_event_data { struct { bool success; } nan_sched_update_done_info; };
struct wpa_supplicant {
    struct nan_capa nan_capa;
    unsigned int num_multichan_concurrent;
    struct nan_data *nan;
    struct nan_de *nan_de;
    u8 schedule_sequence_id;
    struct nan_schedule_config nan_sched[MAX_NAN_RADIOS];
    bool nan_sched_unconfirmed[MAX_NAN_RADIOS];
    struct nan_schedule_update {
        struct nan_schedule_config sched;
        u8 map_id;
    } nan_sched_update;
};

static int driver_sets, driver_clears, driver_stops, local_updates, cdw_calls, cdw_2g, cdw_5g;
static bool active_ndp, update_pending;
static int bandwidth = 20;
static u8 chan_entry_salt;

static bool wpas_nan_ready(struct wpa_supplicant *s) { (void) s; return true; }
static bool wpas_nan_ndp_allowed(struct wpa_supplicant *s) { (void) s; return true; }
static int wpa_drv_nan_config_schedule(struct wpa_supplicant *s, int map_id,
                                       struct nan_schedule_config *cfg)
{
    (void) s;
    assert(map_id == 1);
    if (!cfg)
        driver_stops++;
    else if (cfg->num_channels)
        driver_sets++;
    else
        driver_clears++;
    return 0;
}
static void wpa_drv_nan_stop(struct wpa_supplicant *s) { (void) s; }
static void nan_de_set_cluster_id(struct nan_de *de, const u8 *id) { (void) de; (void) id; }
static void wpas_notify_nan_stopped(struct wpa_supplicant *s) { (void) s; }
static void wpas_notify_nan_sched_update_done(struct wpa_supplicant *s, bool ok) { (void) s; (void) ok; }
static void wpas_nan_update_local_schedule(struct wpa_supplicant *s) { (void) s; local_updates++; }
static void wpas_nan_fill_ndp_schedule(struct wpa_supplicant *s, struct nan_schedule *sched)
{
    (void) s;
    memset(sched, 0, sizeof(*sched));
}
static int get_shared_radio_freqs(struct wpa_supplicant *s, int *freqs, unsigned int len,
                                  bool exclude_current)
{
    (void) s; (void) freqs; (void) len; (void) exclude_current;
    return 0;
}
static int wpas_nan_select_channel_params(struct wpa_supplicant *s, int freq, int *cf1,
                                          int *cf2, int *bw)
{
    (void) s;
    *cf1 = freq;
    *cf2 = 0;
    *bw = bandwidth;
    return 0;
}
static int nan_get_chan_entry(struct nan_data *nan, const struct nan_sched_chan *chan,
                              struct nan_chan_entry *entry)
{
    (void) nan;
    /* Independent of bandwidth, so each field's comparison is tested alone. */
    memset(entry, 0, sizeof(*entry));
    entry->raw[0] = chan->freq & 0xff;
    entry->raw[1] = chan_entry_salt;
    return 0;
}
static void nan_set_cdw_overwrite(struct nan_data *nan, int map_2g, int map_5g)
{
    (void) nan;
    cdw_calls++;
    cdw_2g = map_2g;
    cdw_5g = map_5g;
}
static int nan_convert_sched_to_avail_attrs(struct nan_data *nan, u8 seq, u32 maps,
                                            size_t n_chans, struct nan_chan_schedule *chans,
                                            struct wpabuf *buf, bool potential)
{
    (void) nan; (void) seq; (void) chans; (void) n_chans; (void) potential;
    assert(maps == BIT(1) && buf);
    return 0;
}
static bool nan_has_active_ndp(struct nan_data *nan) { (void) nan; return active_ndp; }
static void nan_set_sched_update_pending(struct nan_data *nan, bool pending)
{
    (void) nan;
    update_pending = pending;
}
#define nan_dump_sched_config(title, cfg) ((void) (title), (void) (cfg))

#include "production.inc"

static struct wpa_supplicant wpa_s;

static int set(const char *cmd)
{
    char buf[200];
    assert(strlen(cmd) < sizeof(buf));
    strcpy(buf, cmd);
    return wpas_nan_sched_config_map(&wpa_s, buf);
}

/* The parsed request must never outlive a call unless it is a deferred update. */
static void assert_no_parsed_leftover(void)
{
    static const struct nan_schedule_config empty;
    if (!wpa_s.nan_sched_update.sched.deferred)
        assert(!memcmp(&wpa_s.nan_sched_update.sched, &empty, sizeof(empty)));
}

static void expect_sent(const char *cmd)
{
    int before = driver_sets + driver_clears;
    assert(set(cmd) == 0);
    assert(driver_sets + driver_clears == before + 1);
    assert_no_parsed_leftover();
}

static void expect_kept(const char *cmd)
{
    int sets = driver_sets, clears = driver_clears, live = live_bufs;
    u8 seq = wpa_s.schedule_sequence_id;
    assert(set(cmd) == 0);
    assert(driver_sets == sets && driver_clears == clears);
    assert(wpa_s.schedule_sequence_id == seq);
    assert(live_bufs == live);
    assert_no_parsed_leftover();
}

static void finish_deferred(bool success)
{
    union wpa_event_data data;
    assert(wpa_s.nan_sched_update.sched.deferred && update_pending);
    data.nan_sched_update_done_info.success = success;
    wpas_nan_sched_update_done(&wpa_s, &data);
    assert(!update_pending);
    assert_no_parsed_leftover();
}

static bool active_is(const char *hex)
{
    const struct nan_schedule_config *cfg = &wpa_s.nan_sched[0];
    unsigned int byte;
    if (cfg->num_channels != 2 || wpabuf_len(cfg->channels[1].time_bitmap) != 4)
        return false;
    for (int i = 0; i < 4; i++) {
        sscanf(hex + 2 * i, "%2x", &byte);
        if (((const u8 *) wpabuf_head(cfg->channels[1].time_bitmap))[i] != byte)
            return false;
    }
    return true;
}

#define A "map_id=1 2437:04040400 5220:5adbdab6"
#define A_BYTE "map_id=1 2437:04040400 5220:5adbdab7"
#define A_REORDERED "map_id=1 5220:5adbdab6 2437:04040400"
#define B "map_id=1 2437:04040400 5220:dadbdbdf"
#define CLEAR "map_id=1"

int main(void)
{
    struct nan_data nan;
    struct nan_de de;
    wpa_s.nan = &nan;
    wpa_s.nan_de = &de;
    wpa_s.num_multichan_concurrent = 2;
    wpa_s.nan_capa.num_radios = 2;
    wpa_s.nan_capa.sched_chans = 4;
    wpa_s.nan_capa.slot_duration = 16;
    wpa_s.nan_capa.schedule_period = 512;
    wpa_s.nan_capa.num_antennas = 0x22;

    /* 1: the first schedule reaches the driver and becomes active. */
    expect_sent(A);
    assert(active_is("5adbdab6") && wpa_s.schedule_sequence_id == 1 && local_updates == 1);

    /* 2: the same schedule again is kept without a driver call. */
    expect_kept(A);
    assert(active_is("5adbdab6") && local_updates == 1);

    /* 3: any change reaches the driver: one bitmap byte, channel order,
     * a bandwidth or Channel Entry change (e.g. after a regulatory change). */
    expect_sent(A_BYTE);
    assert(active_is("5adbdab7"));
    expect_sent(A);
    expect_sent(A_REORDERED);
    expect_sent(A);
    bandwidth = 40;
    expect_sent(A);
    expect_kept(A);
    bandwidth = 20;
    expect_sent(A);
    chan_entry_salt = 1;
    expect_sent(A);
    chan_entry_salt = 0;
    expect_sent(A);

    /* 4: a cleared map is set again through the driver. */
    expect_sent(CLEAR);
    assert(driver_clears == 1 && !wpa_s.nan_sched[0].num_channels);
    expect_sent(A);
    assert(active_is("5adbdab6"));

    /* 5: CDW overwrite flags still apply to an unchanged schedule. */
    expect_kept(A " cdw_overwrite_low_band");
    assert(cdw_calls == 1 && cdw_2g == 1 && cdw_5g == -1);

    /* 6: keep_active keeps any active schedule, but sets one where none runs. */
    expect_kept(B " keep_active");
    assert(active_is("5adbdab6"));
    expect_sent(CLEAR);
    expect_sent(B " keep_active");
    assert(active_is("dadbdbdf"));

    /* 7: after a failed deferred update the radio may run either schedule,
     * so neither the shortcut nor keep_active may skip the driver. */
    active_ndp = true;
    expect_sent(A);
    finish_deferred(false);
    assert(wpa_s.nan_sched_unconfirmed[0] && active_is("dadbdbdf"));
    expect_sent(B);
    finish_deferred(false);
    assert(wpa_s.nan_sched_unconfirmed[0]);
    expect_sent(A " keep_active");
    finish_deferred(true);
    assert(!wpa_s.nan_sched_unconfirmed[0] && active_is("5adbdab6"));
    expect_kept(A);
    expect_kept(B " keep_active");
    /* A later immediate (non-deferred) success also re-enables the shortcut. */
    expect_sent(B);
    finish_deferred(false);
    active_ndp = false;
    expect_sent(A);
    assert(!wpa_s.nan_sched_unconfirmed[0] && active_is("5adbdab6"));
    expect_kept(A);
    /* Clearing the map also settles it. */
    active_ndp = true;
    expect_sent(B);
    finish_deferred(false);
    active_ndp = false;
    expect_sent(CLEAR);
    assert(!wpa_s.nan_sched_unconfirmed[0]);
    expect_sent(A);

    /* 8: NAN stop forgets the schedule and the unconfirmed state. */
    active_ndp = true;
    expect_sent(B);
    finish_deferred(false);
    assert(wpa_s.nan_sched_unconfirmed[0]);
    active_ndp = false;
    wpas_nan_stop_cb(&wpa_s);
    assert(driver_stops == 1 && !wpa_s.nan_sched[0].num_channels);
    assert(!wpa_s.nan_sched_unconfirmed[0] && !wpa_s.nan_sched_unconfirmed[1]);
    expect_sent(B " keep_active");
    expect_kept(B);

    for (int i = 0; i < MAX_NAN_RADIOS; i++)
        clear_sched_config(&wpa_s.nan_sched[i]);
    clear_sched_config(&wpa_s.nan_sched_update.sched);
    assert(live_bufs == 0);
    puts("NAN schedule map: unchanged/keep_active/CDW/failed-deferred/stop PASS (8 cases)");
    return 0;
}
'''


def compile_flags(cc, root):
    """Prefer AddressSanitizer; fall back when the toolchain or runtime lacks it."""
    probe = root / 'probe.c'
    probe.write_text('int main(void) { return 0; }\n')
    flags = ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-fno-sanitize-recover=all']
    # LeakSanitizer needs ptrace, which some containers deny.
    for options in ('', 'detect_leaks=0'):
        env = dict(os.environ, ASAN_OPTIONS=options) if options else dict(os.environ)
        try:
            subprocess.run([cc, *flags, str(probe), '-o', str(root / 'probe')],
                           check=True, capture_output=True)
            subprocess.run([str(root / 'probe')], check=True, capture_output=True, env=env)
        except (subprocess.CalledProcessError, OSError):
            continue
        return flags, env, 'AddressSanitizer' + (' (no leak check)' if options else '')
    return [], dict(os.environ), 'no sanitizer'


def main():
    source = Path(sys.argv[1])
    supplicant = (source / 'wpa_supplicant/nan_supplicant.c').read_text()
    header = (source / 'wpa_supplicant/wpa_supplicant_i.h').read_text()
    driver = (source / 'src/drivers/driver.h').read_text()
    common = (source / 'src/utils/common.c').read_text()
    bitfield = (source / 'src/utils/bitfield.c').read_text()
    utils = [struct(bitfield, 'bitfield')]
    utils += [function(bitfield, name) for name in (
        'bitfield_alloc', 'bitfield_alloc_data', 'bitfield_free',
        'bitfield_union_in_place', 'bitfield_intersects')]
    utils += [function(common, name) for name in ('int_array_includes', 'cstr_token', 'str_token')]
    types = [define(driver, 'MAX_NUM_NAN_SCHEDULE_CHANNELS'), define(header, 'MAX_NAN_RADIOS'),
             define(supplicant, 'NAN_AVAIL_ATTR_MAX_LEN'), struct(driver, 'nan_schedule_config')]
    bodies = [function(supplicant, name) for name in (
        'clear_sched_config', 'wpas_nan_stop_cb', 'nan_sched_config_equal',
        'wpas_nan_sched_config_map', 'wpas_nan_sched_update_done')]
    cc = os.environ.get('CC', 'cc')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / 'utils.inc').write_text('\n\n'.join(utils))
        (root / 'types.inc').write_text('\n'.join(types) + '\n')
        (root / 'production.inc').write_text('\n\n'.join(bodies))
        (root / 'sched.c').write_text(HARNESS)
        flags, env, mode = compile_flags(cc, root)
        subprocess.run([cc, '-std=c99', '-Wall', '-Wextra', '-Werror', *flags,
                        str(root / 'sched.c'), '-o', str(root / 'sched')], check=True)
        print(f'wendyos-nan-sched: {mode}', flush=True)
        subprocess.run([str(root / 'sched')], check=True, env=env)


if __name__ == '__main__':
    main()
