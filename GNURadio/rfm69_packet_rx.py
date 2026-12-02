#!/usr/bin/env python3
"""
rfm69_packet_rx.py - MVP GNU Radio receiver for the Pico/RFM69 'p' packet mode.

What the transmitter sends (see rfm69_gfsk_tx/include/packet.h): 1010 idle all
the time, and a packet whenever a line of text arrives on the Pico's serial port.

    ...1010 idle... | AA AA AA AA | 1A CF FC 1D | LEN | SEQ_HI SEQ_LO text... | CRC_HI CRC_LO | ...1010...
                      preamble      sync word         payload (LEN bytes)       CRC16 over LEN+payload

    GFSK, 915 MHz, 50 kbps, Fdev 25 kHz (h = 1), BT 0.5, MSB first.
    Bit 1 = Fc + Fdev, bit 0 = Fc - Fdev.

Signal chain (one line per GNU Radio block):

    RTL-SDR  (2 Msps, tuned 300 kHz BELOW 915 MHz so the signal isn't on the SDR's DC spike)
      |  complex, 2 Msps, our signal sits at +300 kHz
    freq_xlating_fir_filter   shift +300 kHz down to 0 Hz, low-pass, decimate by 4
      |  complex, 500 ksps = 10 samples per bit
    quadrature_demod          FM discriminator: instantaneous frequency -> float (+1 = +Fdev, -1 = -Fdev)
      |  float, 500 ksps
    dc_blocker                removes the constant part of the signal. Transmitter and SDR crystals
      |                       never agree exactly, so the two tones are not at +/-Fdev but at
      |                       +/-Fdev + offset. The 1010 idle averages to zero, so whatever constant
      |                       is left IS the offset, and the DC blocker subtracts it.
    symbol_sync (Gardner)     clock recovery: picks one sample per bit, at the middle of the bit
      |  float, 50 ksps (1 per bit)
    binary_slicer             > 0 -> 1, < 0 -> 0
      |  uint8 bits (one bit per byte, value 0 or 1)
    PacketDeframer            hunts for the sync word, reads LEN/payload/CRC, checks CRC, reports

Run:   python3 rfm69_packet_rx.py
Test:  python3 test_packet_rx.py   (offline: no SDR needed)
"""

import signal
import sys
import time

import numpy as np
from gnuradio import gr, filter, analog, digital, blocks  # noqa: F401  (analog/blocks used by the test)
from gnuradio.filter import firdes
from gnuradio.fft import window


RF_FREQ_HZ = 915e6          # carrier
BITRATE = 50e3              # RF_BITRATE_BPS
FDEV = 25e3                 # RF_FDEV_HZ
SYNC_WORD = 0x1ACFFC1D      # PKT_SYNC_WORD
SYNC_BITS = 32
MAX_PAYLOAD = 32            # PKT_MAX_PAYLOAD; bigger LEN means we locked onto noise
SYNC_MAX_ERRORS = 2         # accept the sync word with up to this many wrong bits


# ---------------------------------------------------------------------------
# CRC-16/CCITT-FALSE: identical to crc16_ccitt() in packet.cpp.
# poly 0x1021, init 0xFFFF, no reflection, no final XOR. crc16(b"123456789") == 0x29B1.
# ---------------------------------------------------------------------------
def crc16_ccitt(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8                       # next byte into the top 8 bits
        for _ in range(8):
            if crc & 0x8000:                   # top bit set: shift and XOR the polynomial
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


# ---------------------------------------------------------------------------
# PacketDeframer: the bits -> packets state machine (mirror image of the TX one).
# ---------------------------------------------------------------------------
class PacketDeframer(gr.sync_block):
    """
    Input: a stream of hard bits (uint8, each 0 or 1), one per symbol.
    Output: none (it's a sink). Decoded packets are printed and counted.

    States:
      HUNT : shift every bit into a 32-bit register and compare it with SYNC_WORD.
             Counting differing bits (Hamming distance) instead of requiring an exact
             match lets a packet through even if 1-2 sync bits were hit by noise.
             If the register matches the bit-INVERTED sync word, the FM polarity is
             flipped (e.g. a receiver that swaps I/Q), so we invert all bits after it.
      BODY : collect bits into bytes. Byte 0 is LEN, which tells us how many more
             bytes to collect (LEN payload + 2 CRC). Then check the CRC, report,
             and go back to HUNT.
    """

    HUNT, BODY = 0, 1

    def __init__(self, verbose=True):
        gr.sync_block.__init__(self, name="PacketDeframer", in_sig=[np.uint8], out_sig=None)
        self.verbose = verbose
        self.state = self.HUNT
        self.shreg = 0            # last 32 bits seen, newest bit in bit 0
        self.invert = 0           # 0 or 1, XORed onto every body bit
        self.cur_byte = 0         # byte being assembled in BODY
        self.nbits = 0            # bits collected into cur_byte so far
        self.body = bytearray()   # LEN + payload + CRC bytes collected so far
        self.need = 0             # total body bytes we expect (known once LEN arrives)

        # Statistics, read by the GUI timer (plain ints/strings, so reading them
        # from the Qt thread while GNU Radio's thread writes is harmless).
        self.n_ok = 0             # packets with a good CRC
        self.n_bad_crc = 0        # sync found, CRC wrong
        self.n_bad_len = 0        # sync found, LEN impossible (false sync on noise)
        self.n_missed = 0         # gaps in the sequence numbers between good packets
        self.last_seq = None
        self.last_text = ""
        self.last_time = None
        self.packets = []         # every good packet as (seq, payload_bytes), for the test

    # Called by the GNU Radio scheduler with a chunk of input bits.
    def work(self, input_items, output_items):
        bits = input_items[0]
        mask = (1 << SYNC_BITS) - 1
        inv_sync = SYNC_WORD ^ mask

        # One plain Python loop per bit. At 50 kbps that's 50k iterations per
        # second, which a PC handles easily. Fine for an MVP.
        for b in bits:
            b = int(b) & 1
            if self.state == self.HUNT:
                self.shreg = ((self.shreg << 1) | b) & mask
                # popcount of XOR = number of bit positions that differ.
                if bin(self.shreg ^ SYNC_WORD).count("1") <= SYNC_MAX_ERRORS:
                    self._start_body(invert=0)
                elif bin(self.shreg ^ inv_sync).count("1") <= SYNC_MAX_ERRORS:
                    self._start_body(invert=1)
            else:  # BODY
                self.cur_byte = (self.cur_byte << 1) | (b ^ self.invert)   # MSB first
                self.nbits += 1
                if self.nbits == 8:
                    self._got_byte(self.cur_byte)
                    self.cur_byte = 0
                    self.nbits = 0

        return len(bits)   # we used every input item

    def _start_body(self, invert):
        self.state = self.BODY
        self.invert = invert
        self.cur_byte = 0
        self.nbits = 0
        self.body = bytearray()
        self.need = 1          # until LEN arrives, we only know we need 1 byte
        self.shreg = 0         # so the next hunt can't re-trigger on old bits

    def _got_byte(self, byte):
        self.body.append(byte)

        if len(self.body) == 1:                # this was the LEN byte
            length = byte
            if length == 0 or length > MAX_PAYLOAD:
                # Not a real packet: noise happened to look like the sync word.
                self.n_bad_len += 1
                self.state = self.HUNT
                return
            self.need = 1 + length + 2         # LEN + payload + CRC
            return

        if len(self.body) < self.need:
            return                             # keep collecting

        # Whole packet in hand: check the CRC (computed over LEN + payload).
        self.state = self.HUNT
        covered = bytes(self.body[:-2])
        rx_crc = (self.body[-2] << 8) | self.body[-1]
        if crc16_ccitt(covered) != rx_crc:
            self.n_bad_crc += 1
            if self.verbose:
                print(f"[rx] CRC FAIL  body={self.body.hex()}", flush=True)
            return

        payload = covered[1:]                  # drop LEN
        seq = (payload[0] << 8) | payload[1] if len(payload) >= 2 else -1
        text = payload[2:].decode("ascii", errors="replace")

        # Count gaps in the sequence numbers (16-bit wraparound safe).
        if self.last_seq is not None and seq >= 0:
            gap = (seq - self.last_seq - 1) & 0xFFFF
            if gap < 1000:                     # ignore huge jumps, e.g. after a Pico reset
                self.n_missed += gap

        self.n_ok += 1
        self.last_seq = seq
        self.last_text = text
        self.last_time = time.time()
        self.packets.append((seq, payload))
        if self.verbose:
            pol = " (inverted)" if self.invert else ""
            print(f"[rx] OK  seq={seq:5d}  text={text!r}  len={len(payload)}{pol}", flush=True)


# ---------------------------------------------------------------------------
# Rfm69Demod: complex baseband in -> hard bits out (everything between the SDR
# and the deframer). A hier block, so the GUI and the offline test use exactly
# the same chain.
# ---------------------------------------------------------------------------
class Rfm69Demod(gr.hier_block2):
    """
    Input 0 : complex samples at samp_rate, signal centred at +if_offset Hz.
    Output 0: uint8 hard bits (0/1), one per symbol.
    Output 1: float soft symbols, one per symbol (handy for a scope/constellation).
    Output 2: float FM-demodulated signal before clock recovery (for a time scope).
    """

    def __init__(self, samp_rate=2e6, if_offset=300e3, decim=4):
        gr.hier_block2.__init__(
            self, "Rfm69Demod",
            gr.io_signature(1, 1, gr.sizeof_gr_complex),
            gr.io_signaturev(3, 3, [gr.sizeof_char, gr.sizeof_float, gr.sizeof_float]))

        fs = samp_rate / decim                 # 500 ksps
        sps = fs / BITRATE                     # 10 samples per bit

        # 1) Channel filter. Carson's rule: the GFSK signal is about
        #    2*(Fdev + BR/2) = 100 kHz wide, i.e. +/-50 kHz. The cutoff is 80 kHz
        #    so a crystal offset of up to ~30 kHz still fits inside.
        #    Transition width 40 kHz keeps the filter short (~150 taps).
        #    The xlating filter also mixes by -if_offset, which moves our signal
        #    from +300 kHz to 0 Hz before filtering, then keeps 1 sample in 4.
        taps = firdes.low_pass(1.0, samp_rate, 80e3, 40e3, window.WIN_HAMMING)
        self.chan = filter.freq_xlating_fir_filter_ccf(decim, taps, if_offset, samp_rate)

        # 2) FM discriminator. It outputs gain * (phase change per sample).
        #    A tone at +Fdev advances the phase by 2*pi*Fdev/fs per sample, so
        #    gain = fs / (2*pi*Fdev) makes +Fdev come out as +1.0 and -Fdev as -1.0.
        self.fm = analog.quadrature_demod_cf(fs / (2 * np.pi * FDEV))

        # 3) Remove the frequency offset (shows up as a constant on top of +/-1).
        #    Length 4000 samples = 400 bits = 8 ms average. It has to be longer than
        #    a packet (~350 bits max), or it follows the data: text has unequal
        #    numbers of 1s and 0s (spaces, '@', '~'), which shifts the slicer
        #    threshold and causes CRC failures. 100 bits was too short for typed text.
        self.dcb = filter.dc_blocker_ff(4000, True)

        # 4) Clock recovery. Gardner works on the signal at 2 samples per bit
        #    internally and needs no decisions, and the 1010 idle gives it a
        #    transition on every bit, so it stays locked between packets.
        #    loop_bw 0.045 is the usual starting point; damping 1.0 = critically damped.
        #    max_deviation 1.5 lets the clock drift up to 1.5 samples/bit, much
        #    more than any crystal error.
        self.sync = digital.symbol_sync_ff(
            digital.TED_GARDNER,
            sps,          # nominal samples per symbol
            0.045,        # loop bandwidth
            1.0,          # damping factor
            1.0,          # TED gain (amplitude ~1 after the discriminator scaling)
            1.5,          # max deviation from sps
            1,            # output samples per symbol
            digital.constellation_bpsk().base(),   # slicer (not used by Gardner, required arg)
            digital.IR_MMSE_8TAP,                  # interpolator between samples
            128, [])

        # 5) Hard decision: > 0 is a 1 (Fc + Fdev), < 0 is a 0.
        self.slicer = digital.binary_slicer_fb()

        self.connect(self, self.chan, self.fm, self.dcb, self.sync, self.slicer, (self, 0))
        self.connect(self.sync, (self, 1))
        self.connect(self.dcb, (self, 2))


# ---------------------------------------------------------------------------
# The live GUI: RTL-SDR -> Rfm69Demod -> PacketDeframer, plus spectrum,
# waterfall, a scope of the demodulated signal, and a packet status line.
# ---------------------------------------------------------------------------
def run_gui():
    from PyQt5 import Qt, sip
    from gnuradio import qtgui
    import osmosdr

    class Rfm69PacketRx(gr.top_block, Qt.QWidget):
        def __init__(self):
            gr.top_block.__init__(self, "rfm69_packet_rx", catch_exceptions=True)
            Qt.QWidget.__init__(self)
            self.setWindowTitle("RFM69 packet RX")
            self.resize(1000, 1000)
            layout = Qt.QVBoxLayout(self)

            samp_rate = 2e6
            if_offset = 300e3
            rf_gain = 20
            fc = RF_FREQ_HZ - if_offset        # where the SDR actually tunes

            # Packet status line, refreshed by a Qt timer below.
            self.status = Qt.QLabel("waiting for packets...")
            self.status.setStyleSheet("font: 14pt monospace;")
            layout.addWidget(self.status)

            # RF gain control, same as rfm69_rx_blinky.
            gain = Qt.QDoubleSpinBox()
            gain.setPrefix("RF gain (dB): ")
            gain.setRange(0, 49.6)
            gain.setSingleStep(0.1)
            gain.setValue(rf_gain)
            gain.valueChanged.connect(lambda g: self.src.set_gain(g, 0))
            layout.addWidget(gain)

            # SDR source (same settings as rfm69_rx_blinky).
            self.src = osmosdr.source(args="numchan=1")
            self.src.set_sample_rate(samp_rate)
            self.src.set_center_freq(fc, 0)
            self.src.set_freq_corr(0, 0)       # ppm correction; set if your dongle is far off
            self.src.set_gain_mode(False, 0)
            self.src.set_gain(rf_gain, 0)

            self.demod = Rfm69Demod(samp_rate, if_offset)
            self.deframer = PacketDeframer(verbose=True)

            # Spectrum + waterfall of the raw SDR samples.
            freq_sink = qtgui.freq_sink_c(1024, window.WIN_BLACKMAN_hARRIS, fc, samp_rate, "Spectrum", 1, None)
            freq_sink.set_y_axis(-140, 10)
            layout.addWidget(sip.wrapinstance(freq_sink.qwidget(), Qt.QWidget))

            wf_sink = qtgui.waterfall_sink_c(1024, window.WIN_BLACKMAN_hARRIS, fc, samp_rate, "Waterfall", 1, None)
            wf_sink.set_intensity_range(-140, 10)
            layout.addWidget(sip.wrapinstance(wf_sink.qwidget(), Qt.QWidget))

            # Scope of the FM-demodulated signal at 500 ksps. 2000 samples = 4 ms;
            # a packet lasts up to ~7 ms. Idle looks like a fast square-ish wave;
            # a packet shows up as an irregular stretch. Free-running, so press
            # pause (middle mouse menu) to freeze one.
            scope = qtgui.time_sink_f(2000, samp_rate / 4, "FM demod (after DC block)", 1, None)
            scope.set_y_axis(-2, 2)
            layout.addWidget(sip.wrapinstance(scope.qwidget(), Qt.QWidget))

            self.connect(self.src, freq_sink)
            self.connect(self.src, wf_sink)
            self.connect(self.src, self.demod)
            self.connect((self.demod, 0), self.deframer)
            self.connect((self.demod, 1), blocks.null_sink(gr.sizeof_float))
            self.connect((self.demod, 2), scope)

            # Update the status line 5x per second from the deframer's counters.
            self.timer = Qt.QTimer()
            self.timer.timeout.connect(self._update_status)
            self.timer.start(200)

        def _update_status(self):
            d = self.deframer
            age = f"{time.time() - d.last_time:4.1f}s ago" if d.last_time else "never"
            self.status.setText(
                f"OK {d.n_ok}   CRC fail {d.n_bad_crc}   missed {d.n_missed}   "
                f"last seq {d.last_seq}  '{d.last_text}'  ({age})")

        def closeEvent(self, event):
            self.stop()
            self.wait()
            event.accept()

    qapp = Qt.QApplication(sys.argv)
    tb = Rfm69PacketRx()
    tb.start()
    tb.show()

    def sig_handler(sig=None, frame=None):
        tb.stop()
        tb.wait()
        Qt.QApplication.quit()

    signal.signal(signal.SIGINT, sig_handler)
    signal.signal(signal.SIGTERM, sig_handler)
    # Wake Python every 500 ms so Ctrl+C works while Qt's loop runs.
    tick = Qt.QTimer()
    tick.start(500)
    tick.timeout.connect(lambda: None)
    qapp.exec_()


if __name__ == "__main__":
    run_gui()
