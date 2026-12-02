#!/usr/bin/env python3
"""
test_packet_rx.py - offline end-to-end test of the serial-to-packet link (no SDR, no Pico).

  1. Compile the firmware's real framer (rfm69_gfsk_tx/src/packet.cpp) for this PC
     with packet_host.cpp, and feed it lines of text as if typed over serial.
  2. GFSK-modulate its output with GNU Radio's gfsk_mod (BT 0.5, Fdev 25 kHz,
     50 kbps), at the SDR's 2 Msps.
  3. Make it look like the real RTL-SDR capture: move it to +300 kHz (the IF
     offset), add a crystal frequency offset, add noise.
  4. Run it through the exact Rfm69Demod + PacketDeframer the GUI uses and check
     every line comes out intact, in order, with consecutive sequence numbers.

Run:  python3 test_packet_rx.py     (needs GNU Radio, NumPy and a C++ compiler)
"""
import os
import subprocess
import sys
import tempfile

import numpy as np
from gnuradio import gr, blocks, analog, digital

from rfm69_packet_rx import (Rfm69Demod, PacketDeframer, crc16_ccitt,
                             BITRATE, FDEV, MAX_PAYLOAD)

SAMP_RATE = 2e6
IF_OFFSET = 300e3
HERE = os.path.dirname(os.path.abspath(__file__))
TX = os.path.join(HERE, "rfm69_gfsk_tx")
MAX_TEXT = MAX_PAYLOAD - 2                  # payload minus the 2-byte sequence number

# Serial lines: every padding size, the one-packet limit, lines that must be split,
# and long runs of one character (the hardest case for the receiver's DC blocker).
LINES = ["a", "ab", "abc", "abcd", "abcde", "TEST TEST DIRAC",
         "x" * MAX_TEXT, "y" * (MAX_TEXT + 1), " " * 60, "~" * 60,
         "@" * 30, "The quick brown fox jumps over the lazy dog. " * 2,
         "0123456789" * 12 + "01234567"]


def build_host(outdir: str) -> str:
    exe = os.path.join(outdir, "packet_host")
    subprocess.run(["c++", "-std=gnu++17", "-Wall", "-Werror", "-I", os.path.join(TX, "include"),
                    os.path.join(HERE, "packet_host.cpp"), os.path.join(TX, "src", "packet.cpp"),
                    "-o", exe], check=True)
    return exe


def firmware_stream(exe: str, lines):
    """On-air bytes the firmware produces for these serial lines, plus the first seq."""
    p = subprocess.run([exe, *lines], check=True, capture_output=True)
    return p.stdout, int(p.stderr)


def run(data: bytes, freq_offset_hz: float, noise_amp: float):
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

    return deframer


def main():
    # Sanity-check the CRC against the published check value.
    assert crc16_ccitt(b"123456789") == 0x29B1, "CRC-16/CCITT-FALSE check value wrong"
    print("CRC check value 0x29B1: OK")

    chunks = [line[i:i + MAX_TEXT] for line in LINES for i in range(0, len(line), MAX_TEXT)]
    with tempfile.TemporaryDirectory() as tmp:
        data, first = firmware_stream(build_host(tmp), LINES)
    print("firmware framer API checks: OK")

    failures = 0
    # (crystal offset in Hz, noise amplitude). Signal amplitude is 1.0.
    for off, noise in [(0, 0.0), (0, 0.3), (10e3, 0.3), (-15e3, 0.3), (10e3, 0.5)]:
        d = run(data, off, noise)
        seqs = [s for s, _ in d.packets]
        texts = [p[2:].decode("ascii", errors="replace") for _, p in d.packets]
        ok = texts == chunks and seqs == list(range(first, first + len(chunks)))
        failures += not ok
        print(f"offset {off/1e3:+6.1f} kHz  noise {noise:.1f}:  decoded {len(seqs)}/{len(chunks)}  "
              f"crc_fail={d.n_bad_crc}  bad_len={d.n_bad_len}  {'PASS' if ok else 'FAIL'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
