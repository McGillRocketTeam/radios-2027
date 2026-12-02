// packet_host.cpp - runs the real firmware framer (packet.cpp) on the PC for test_packet_rx.py.
// Each argument is one serial line. The on-air bytes are written to stdout.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "packet.h"

static void emit(uint32_t w) {
    for (int s = 24; s >= 0; s -= 8) putchar((w >> s) & 0xFF);
}

static void check_api(void) {
    char big[PKT_MAX_LINE + 1];
    memset(big, 'x', sizeof(big));

    packet_reset();
    for (int i = 0; i < 100000; i++) assert(packet_next_word() == PKT_IDLE_WORD);  // no input, no packets
    assert(packet_count() == 0 && !packet_busy());
    assert(!packet_send("", 0));
    assert(!packet_send(big, PKT_MAX_LINE + 1));
    assert(packet_send(big, PKT_MAX_LINE));
    assert(packet_busy());
    assert(!packet_send("y", 1));                 // one line at a time

    packet_reset();                               // drops the queued line
    assert(!packet_busy());
    for (int i = 0; i < 100; i++) assert(packet_next_word() == PKT_IDLE_WORD);

    assert(packet_send("z", 1));                  // after reset, idle settles first
    packet_reset();
    assert(packet_send("z", 1));
    for (int i = 0; i < PKT_GAP_WORDS; i++) assert(packet_next_word() == PKT_IDLE_WORD);
    assert(packet_next_word() == PKT_IDLE_WORD);  // 4 preamble bytes
    assert(packet_next_word() == PKT_SYNC_WORD);
}

int main(int argc, char **argv) {
    check_api();
    while (packet_busy()) packet_next_word();
    packet_reset();
    uint16_t first = (uint16_t)(packet_last_seq() + 1);
    fprintf(stderr, "%u\n", first);               // first sequence number in this stream

    for (int i = 0; i < 64; i++) emit(packet_next_word());
    for (int a = 1; a < argc; a++) {              // lines arrive back to back, like a paste
        assert(packet_send(argv[a], strlen(argv[a])));
        while (packet_busy()) emit(packet_next_word());
    }
    for (int i = 0; i < 64; i++) emit(packet_next_word());
    return 0;
}
