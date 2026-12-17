/* Identification block at the start of the resident mod area (RAM 0x770400). */
#include "fw.h"

__attribute__((section(".text.entry"), used))
const char mod_id[32] = "XPRO1MOD 0.1 film";

void mod_entry(void) {}
