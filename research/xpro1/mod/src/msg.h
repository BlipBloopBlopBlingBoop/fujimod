#ifndef MSG_H
#define MSG_H
#include "fw.h"

struct msg_line {
    const u16 *text;
    u16 hscale, vscale;
    u32 align;
};
struct msg_entry {
    u16 width;
    s8 lines;
    u8 pad;
    const struct msg_line *line;
};
struct msg_layout {
    u16 f[5];
};

#include "msg_new.h"

#define MSG_MAX (MSG_FIRST_NEW + NEW_MSG_COUNT - 1)
#endif
