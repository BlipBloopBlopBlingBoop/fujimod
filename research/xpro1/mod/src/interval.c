/* Interval timer (session 21): shooting menu page 6 INTERVAL TIMER (setting 0x19C:
 * 0 OFF, 1..7 = 2 s, 5 s, 10 s, 30 s, 1 min, 5 min, 15 min).
 *
 * HOOK: the 10 ms key scan callback 0x85A840 debounces every key signal (events go to
 * the queue 0x9DE38C, count 0x9DE34C, through 0x858EA0; release = id | 0x80) and then
 * calls the dispatcher 0x859D8C, which hands each event to 0x859C54 and clears the
 * count. That call (at 0x85A8B0) now goes to mod_keytick: it reads this tick's events
 * (all from the debouncer, so all from the user), then appends its own events the way
 * 0x858EA0 does and calls the dispatcher. S1 (half press) = 7, S2 (full press) = 8.
 *
 * START: with the timer set, the user's own full press (S2 down) takes the first frame
 * and starts the sequence. Every interval (press to press) the mod presses S1, then S2
 * 30 ms later, releases S2 150 ms after that and S1 20 ms later.
 * STOP: a user press of S1, S2, MENU/OK, DISP/BACK, PLAY or Q, or the timer set OFF.
 * AUTO POWER OFF: held off while a sequence runs (apo_refresh below). */
#include "fw.h"

u32 mod_cfg_get(u32 id);
#define SID_INTERVAL 0x19C

#define KEYQ 0x009DE38Cu
#define KEYQ_COUNT 0x009DE34Cu
#define KEY_OK 0x01
#define KEY_S1 0x07
#define KEY_S2 0x08
#define KEY_DISPBACK 0x1D
#define KEY_PLAY 0x1E
#define KEY_QUICK 0x2F
#define KEY_UP 0x80

typedef void (*fw_void_fn)(void);
#define fw_key_dispatch ((fw_void_fn)0x00859D8Cu)

/* 10 ms ticks per interval setting */
static const u32 iv_ticks[8] = {0, 200, 500, 1000, 3000, 6000, 30000, 90000};

static u32 iv_running, iv_timer, iv_phase, iv_shots;

static void key_post(u32 code)
{
    u32 n = REG32(KEYQ_COUNT);
    if (n >= 16)
        return;
    REG32(KEYQ + 4 * n) = code;
    REG32(KEYQ_COUNT) = n + 1;
}

static int stops(u32 c)
{
    return c == KEY_S1 || c == KEY_S2 || c == KEY_OK || c == KEY_DISPBACK ||
           c == KEY_PLAY || c == KEY_QUICK;
}

/* AUTO POWER OFF is a firmware software timer: table 0x40A8C1A4 (uncached), 32 entries
 * of {active, remaining, reload, periodic, callback}, counted down by the service 0x81164C
 * every 2.5 ms (2 MIN = 48000); a key press reloads it, expiry calls 0xEE5228, which posts
 * message 0xA02 (power off). While a sequence runs the entry with that callback is
 * reloaded once a second, so the camera stays on between frames however long the
 * interval; a user key press stops the sequence and the normal countdown takes over. */
#define SWT_TABLE 0x40A8C1A4u
#define SWT_COUNT 32
#define APO_CALLBACK 0x00EE5228u
static u32 iv_apo;

static void apo_refresh(void)
{
    for (u32 k = 0; k < SWT_COUNT; k++) {
        u32 e = SWT_TABLE + 0x14 * k;
        if (REG32(e) == 1 && REG32(e + 0x10) == APO_CALLBACK)
            REG32(e + 4) = REG32(e + 8);
    }
}

static void interval_tick(void)
{
    u32 sel = mod_cfg_get(SID_INTERVAL), n = REG32(KEYQ_COUNT), k;
    if (sel == 0 || sel > 7) {
        iv_running = 0;
        return;
    }
    for (k = 0; k < n && k < 16; k++) {
        u32 c = REG32(KEYQ + 4 * k);
        if (!iv_running) {
            if (c == KEY_S2) {                     /* the user's own first frame */
                iv_running = 1;
                iv_timer = iv_ticks[sel];
                iv_phase = 0;
                iv_shots = 1;
            }
        } else if (stops(c)) {
            iv_running = 0;
        }
    }
    if (!iv_running)
        return;
    if (++iv_apo >= 100) {                         /* once a second: keep AUTO POWER OFF away */
        iv_apo = 0;
        apo_refresh();
    }
    if (iv_timer)
        iv_timer--;
    if (iv_phase == 0) {                           /* waiting for the next frame */
        if (iv_timer)
            return;
        iv_timer = iv_ticks[sel];                  /* interval runs press to press */
        iv_shots++;
        iv_phase = 1;
    }
    switch (iv_phase) {
    case 1:  key_post(KEY_S1); break;
    case 4:  key_post(KEY_S2); break;
    case 19: key_post(KEY_S2 | KEY_UP); break;
    case 21: key_post(KEY_S1 | KEY_UP); break;
    }
    iv_phase = iv_phase >= 21 ? 0 : iv_phase + 1;
}

void mod_aids_tick(void);   /* aids.c: highlight warning and zebra */

/* replaces "bl 0x859D8C" at 0x85A8B0 */
void mod_keytick(void)
{
    interval_tick();
    fw_key_dispatch();
    mod_aids_tick();
}

u32 mod_interval_shots(void)
{
    return iv_running ? iv_shots : 0;
}
