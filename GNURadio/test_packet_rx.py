#!/usr/bin/env python3
"""
test_packet_rx.py - offline end-to-end test of rfm69_packet_rx.py (no SDR, no Pico).

  1. Build the same bitstream the firmware's 'p' mode sends (Python copy of
     build_packet() in rfm69_gfsk_tx/src/packet.cpp): 1010 idle, then packets.
  2. GFSK-modulate it with GNU Radio's gfsk_mod (BT 0.5, Fdev 25 kHz, 50 kbps),
     at the SDR's 2 Msps.
  3. Make it look like the real RTL-SDR capture: move it to +300 kHz (the IF
     offset), add a crystal frequency offset, add noise.
  4. Run it through the exact Rfm69Demod + PacketDeframer the GUI uses and check
     every packet comes out with the right sequence number and text.

Run:  python3 test_packet_rx.py
"""
import sys

import numpy as np
from gnuradio import gr, blocks, analog, digital

from rfm69_packet_rx import (Rfm69Demod, PacketDeframer, crc16_ccitt,
                             SYNC_WORD, BITRATE, FDEV)

SAMP_RATE = 2e6
IF_OFFSET = 300e3


def build_packet(seq: int) -> bytes:
    """Python copy of build_packet() in packet.cpp. Keep the two in step."""
    payload = bytes([seq >> 8 & 0xFF, seq & 0xFF]) + b"HOPERF"
    body = bytes([len(payload)]) + payload
    crc = crc16_ccitt(body)
    pkt = b"\xAA" * 4 + SYNC_WORD.to_bytes(4, "big") + body + bytes([crc >> 8, crc & 0xFF])
    while len(pkt) % 4:
        pkt += b"\xAA"          # pad to a whole 32-bit word, like the firmware
    return pkt


def build_stream(n_packets: int, idle_bytes: int) -> bytes:
    """Idle, packet, idle, packet, ... idle. Real firmware idles 1 s (6250 bytes);
    we use less so the test runs fast. The receiver doesn't care about the gap."""
    out = bytearray(b"\xAA" * idle_bytes)
    for seq in range(n_packets):
        out += build_packet(seq)
        out += b"\xAA" * idle_bytes
    return bytes(out)


def run(freq_offset_hz: float, noise_amp: float, n_packets=8, idle_bytes=1000):
    data = build_stream(n_packets, idle_bytes)
    sps = int(SAMP_RATE / BITRATE)                    # 40 samples per bit at 2 Msps

    tb = gr.top_block()
    src = blocks.vector_source_b(list(data), False)   # packed bytes, sent MSB first
    # gfsk_mod: sensitivity is radians of phase per sample per unit of NRZ (+/-1),
    # so a deviation of FDEV Hz needs 2*pi*FDEV/SAMP_RATE.
    mod = digital.gfsk_mod(samples_per_symbol=sps,
                           sensitivity=2 * np.pi * FDEV / SAMP_RATE, bt=0.5)
    # Mixing with a tone shifts the whole signal to +IF_OFFSET + crystal offset.
    lo = analog.sig_source_c(SAMP_RATE, analog.GR_COS_WAVE, IF_OFFSET + freq_offset_hz, 1.0)
    mix = blocks.multiply_cc()
    noise = analog.noise_source_c(analog.GR_GAUSSIAN, noise_amp, 1234)
    add = blocks.add_cc()

    demod = Rfm69Demod(SAMP_RATE, IF_OFFSET)
    deframer = PacketDeframer(verbose=False)

    tb.connect(src, mod, (mix, 0))
    tb.connect(lo, (mix, 1))
    tb.connect(mix, (add, 0))
    tb.connect(noise, (add, 1))
    tb.connect(add, demod)
    tb.connect((demod, 0), deframer)
    tb.connect((demod, 1), blocks.null_sink(gr.sizeof_float))
    tb.connect((demod, 2), blocks.null_sink(gr.sizeof_float))
    tb.run()   # vector source ends -> mod ends -> whole graph stops

    seqs = [s for s, _ in deframer.packets]
    texts_ok = all(p[2:] == b"HOPERF" for _, p in deframer.packets)
    return seqs, texts_ok, deframer


def main():
    # Sanity-check the CRC against the published check value.
    assert crc16_ccitt(b"123456789") == 0x29B1, "CRC-16/CCITT-FALSE check value wrong"
    print("CRC check value 0x29B1: OK")

    n = 8
    failures = 0
    # (crystal offset in Hz, noise amplitude). Signal amplitude is 1.0.
    for off, noise in [(0, 0.0), (0, 0.3), (10e3, 0.3), (-15e3, 0.3), (10e3, 0.5)]:
        seqs, texts_ok, d = run(off, noise, n_packets=n)
        ok = seqs == list(range(n)) and texts_ok
        failures += not ok
        print(f"offset {off/1e3:+6.1f} kHz  noise {noise:.1f}:  decoded {len(seqs)}/{n}  "
              f"seqs={seqs}  crc_fail={d.n_bad_crc}  bad_len={d.n_bad_len}  "
              f"{'PASS' if ok else 'FAIL'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
