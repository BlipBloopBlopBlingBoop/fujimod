"""Button presses and screenshots for the emulated X-Pro1.

Keys come from the signal table 0x85B834 and the key name table 0x776D2C:
  ADC ladder ch6: UP (signal 2, 0x2F1-0x354), DOWN (3, 0x21B-0x291), LEFT (4, 0x155-0x1C7),
                  RIGHT (5, 0x97-0xFB); released = 0x020 (release filter: <= 0x64).
  ADC ladder ch7: VIEW (0x25, 0-0x64), QUICK (0x2F, 0x1E0-0x215), DISPBACK (0x1D,
                  0x28B-0x2B9), OK (1, MENU/OK, 0x2DE-0x307), AE_LOCK (0x1A, 0x310-0x335);
                  released = 0x346 (release filter: 0x338..0x354).
  GPIO: PLAY (0x1E, port 2 bit 12, active low), FMODE (0xC, p0.10, low),
        CMDL_PUSH (0x29, p0.11, low), EVF_OVF (0x27, p4.4, low), POWER (6, p2.10, high).
Timing: the firmware samples and debounces keys from its timer tasks; holding a key for
~100M instructions (both cores) and releasing for as long works in practice."""
import os

import xp1vg

ADC_KEYS = {"UP": (6, 0x322), "DOWN": (6, 0x256), "LEFT": (6, 0x18E), "RIGHT": (6, 0xC9),
            "VIEW": (7, 0x30), "QUICK": (7, 0x1FA), "BACK": (7, 0x2A2), "OK": (7, 0x2F2),
            "AEL": (7, 0x322)}
GPIO_KEYS = {"PLAY": (2, 12, 0), "FMODE": (0, 10, 0), "CMDPUSH": (0, 11, 0),
             "EVFOVF": (4, 4, 0), "POWER": (2, 10, 1)}
RELEASED_ADC = {6: 0x020, 7: 0x346}


def helpers(m):
    def set_key(name, down):
        if name in ADC_KEYS:
            ch, val = ADC_KEYS[name]
            m.aux.adc = list(m.aux.adc)
            m.aux.adc[ch] = val if down else RELEASED_ADC[ch]
        else:
            port, bit, active = GPIO_KEYS[name]
            v = m.gpio.inputs.get(port, 0)
            level = active if down else 1 - active
            m.gpio.inputs[port] = (v & ~(1 << bit)) | (level << bit)

    def run(insns=100_000_000):
        m.run(insns, 1000)

    def press(name, hold=100_000_000, after=150_000_000):
        set_key(name, True)
        run(hold)
        set_key(name, False)
        run(after)

    def shot(path, addr=None):
        vg = m.display.vg
        a = addr if addr is not None else vg.regs.get(0x200, 0x419FB100)
        xp1vg.save_surface(m.dram, a, 640, 480, 0xA00, path)
        return a

    return {"set_key": set_key, "run": run, "press": press, "shot": shot}
