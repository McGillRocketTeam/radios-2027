#include <string.h>
#include "packet.h"

//the packet currently going out; empty (pos == len) means we are idling on 0xAA
static uint8_t pkt_buf[PKT_PREAMBLE_BYTES + 4 + 1 + PKT_MAX_PAYLOAD + 2 + 3];
static size_t  pkt_len = 0;
static size_t  pkt_pos = 0;

//the serial line waiting to be sent, consumed PKT_MAX_TEXT bytes per packet
static char   line[PKT_MAX_LINE];
static size_t line_len = 0;
static size_t line_pos = 0;

static uint32_t gap = PKT_GAP_WORDS;     // idle words still owed before the next packet
static uint16_t seq = 0;                 // increments once per packet
static uint32_t sent = 0;                // packets started since boot


//CRC function running a shift and XOR operation
static uint16_t crc16_ccitt(const uint8_t *data, size_t n) {
    uint16_t crc = 0xFFFF; //start with 32 1's
    for (size_t i = 0; i < n; i++) {
        crc ^= (uint16_t)data[i] << 8;  // xor bottom 24 bits         
        for (int b = 0; b < 8; b++) {
            // if the top bit is 1, shift and XOR in the polynomial; otherwise just shift.
            crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
        }
    }
    return crc;
}


static void build_packet(const char *text, size_t text_len) {
    size_t i = 0;
    for (int k = 0; k < PKT_PREAMBLE_BYTES; k++) pkt_buf[i++] = 0xAA; //start with preamble

    //load in the sync word msb first
    pkt_buf[i++] = (uint8_t)(PKT_SYNC_WORD >> 24);
    pkt_buf[i++] = (uint8_t)(PKT_SYNC_WORD >> 16);
    pkt_buf[i++] = (uint8_t)(PKT_SYNC_WORD >> 8);
    pkt_buf[i++] = (uint8_t)(PKT_SYNC_WORD);

    size_t crc_start = i;                       // CRC covers LEN + PAYLOAD
    pkt_buf[i++] = (uint8_t)(2 + text_len);     // LEN
    pkt_buf[i++] = (uint8_t)(seq >> 8);         // sequence number, high byte first
    pkt_buf[i++] = (uint8_t)(seq);
    memcpy(&pkt_buf[i], text, text_len);        // place text in packet
    i += text_len;

    uint16_t crc = crc16_ccitt(&pkt_buf[crc_start], i - crc_start); //add crc after payload
    pkt_buf[i++] = (uint8_t)(crc >> 8);
    pkt_buf[i++] = (uint8_t)(crc);

    while (i % 4) pkt_buf[i++] = 0xAA; //pad to a whole word

    pkt_len = i;
    pkt_pos = 0;
    seq++;       // next packet gets the next number (wraps 65535 -> 0)
    sent++;
}


void packet_reset(void) {
    pkt_pos = pkt_len = 0;
    line_pos = line_len = 0;
    gap = PKT_GAP_WORDS;
}

bool packet_send(const char *text, size_t len) {
    if (len == 0 || len > PKT_MAX_LINE || packet_busy()) return false;
    memcpy(line, text, len);
    line_len = len;
    line_pos = 0;
    return true;
}

bool packet_busy(void) { return pkt_pos < pkt_len || line_pos < line_len; }

uint32_t packet_next_word(void) { //state machine
    if (pkt_pos >= pkt_len) {                       // IDLE
        if (gap > 0) { gap--; return PKT_IDLE_WORD; }
        if (line_pos >= line_len) return PKT_IDLE_WORD;   // nothing typed: keep preambling

        size_t n = line_len - line_pos;
        if (n > PKT_MAX_TEXT) n = PKT_MAX_TEXT;
        build_packet(&line[line_pos], n);           // and fall into SENDING
        line_pos += n;
    }

    // SENDING: pack 4 bytes into one word, first byte in the top 8 bits, because the
    // PIO shifts out MSB first.
    uint32_t w = ((uint32_t)pkt_buf[pkt_pos]     << 24) |
                 ((uint32_t)pkt_buf[pkt_pos + 1] << 16) |
                 ((uint32_t)pkt_buf[pkt_pos + 2] << 8)  |
                 ((uint32_t)pkt_buf[pkt_pos + 3]);
    pkt_pos += 4;
    if (pkt_pos >= pkt_len) gap = PKT_GAP_WORDS;    // packet finished
    return w;
}

uint16_t packet_last_seq(void) { return (uint16_t)(seq - 1); }
uint32_t packet_count(void)    { return sent; }
