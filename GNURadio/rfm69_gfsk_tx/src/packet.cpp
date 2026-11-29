#include <Arduino.h>      
#include <string.h>       
#include "packet.h"

//two stats IDLE for constant 0xAA and sending for the packet every second
enum class PktState : uint8_t {
    IDLE,      
    SENDING
};

static PktState state = PktState::IDLE;

//index setups used later
static uint8_t pkt_buf[PKT_PREAMBLE_BYTES + 4 + 1 + PKT_MAX_PAYLOAD + 2 + 3];
static size_t  pkt_len = 0;  
static size_t  pkt_pos = 0;   

static absolute_time_t next_packet_at;   // when the next packet should start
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


static void build_packet(void) {
    size_t i = 0;
    for (int k = 0; k < PKT_PREAMBLE_BYTES; k++) pkt_buf[i++] = 0xAA; //start with preamble

    //load in the sync word msb first
    pkt_buf[i++] = (uint8_t)(PKT_SYNC_WORD >> 24);
    pkt_buf[i++] = (uint8_t)(PKT_SYNC_WORD >> 16);
    pkt_buf[i++] = (uint8_t)(PKT_SYNC_WORD >> 8);
    pkt_buf[i++] = (uint8_t)(PKT_SYNC_WORD);

    static const char text[] = "TEST TEST DIRAC";      // sizeof includes the '\0' terminator
    uint8_t payload[PKT_MAX_PAYLOAD];
    size_t  plen = 0;
    payload[plen++] = (uint8_t)(seq >> 8);     // sequence number, high byte first
    payload[plen++] = (uint8_t)(seq);
    memcpy(&payload[plen], text, sizeof(text) - 1);   // copy the text without its '\0'
    plen += sizeof(text) - 1;

    
    size_t crc_start = i;                       // CRC covers LEN + PAYLOAD
    pkt_buf[i++] = (uint8_t)plen; //add seq number
    memcpy(&pkt_buf[i], payload, plen); //place payload in packet
    i += plen; //add payload length to index


    uint16_t crc = crc16_ccitt(&pkt_buf[crc_start], i - crc_start); //add crc after payload
    pkt_buf[i++] = (uint8_t)(crc >> 8); 
    pkt_buf[i++] = (uint8_t)(crc);

    while (i % 4) pkt_buf[i++] = 0xAA; //more scramble

    pkt_len = i;
    pkt_pos = 0;
    seq++;       // next packet gets the next number (wraps 65535 -> 0)
    sent++;
}


void packet_reset(void) {
    state = PktState::IDLE;
    pkt_pos = pkt_len = 0;
    next_packet_at = make_timeout_time_ms(PKT_INTERVAL_MS);
}

uint32_t packet_next_word(void) { //state machine
    switch (state) {
    case PktState::IDLE:
        if (!time_reached(next_packet_at)) {
            return PKT_IDLE_WORD;              //return scramble
        }
        //if time is reaching then packet should be sent, update time and let it fallthrough sm
        next_packet_at = delayed_by_ms(next_packet_at, PKT_INTERVAL_MS);
        build_packet();
        state = PktState::SENDING; 
        [[fallthrough]];// Fall through so this call already returns the first packet word.

    case PktState::SENDING: {
        // Pack 4 bytes into one word, first byte in the top 8 bits, because the
        // PIO shifts out MSB first.
        uint32_t w = ((uint32_t)pkt_buf[pkt_pos]     << 24) |
                     ((uint32_t)pkt_buf[pkt_pos + 1] << 16) |
                     ((uint32_t)pkt_buf[pkt_pos + 2] << 8)  |
                     ((uint32_t)pkt_buf[pkt_pos + 3]);
        pkt_pos += 4;
        if (pkt_pos >= pkt_len) state = PktState::IDLE;   // packet finished
        return w;
    }
    }
    return PKT_IDLE_WORD;   // not reached; keeps the compiler happy
}

uint16_t packet_last_seq(void) { return (uint16_t)(seq - 1); }
uint32_t packet_count(void)    { return sent; }
