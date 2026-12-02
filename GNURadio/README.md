# GNU Radio RFM69 bench tools

See [PACKET_RX.md](PACKET_RX.md) for the TX and RX block diagrams.

This folder provides a packet receiver, an offline regression test, and Pico 2 firmware for bench experiments with the RFM69HCW. The standalone spectrum and waterfall monitor is an optional diagnostic. See the [repository guide](../AGENTS.md) for how these tools fit into radio configuration, data collection, and analysis.

## Run

Commands below start in `GNURadio/`. On Arch/Omarchy, use system Python with GNU Radio 3.10, NumPy, PyQt5, and the `osmosdr` bindings from `gnuradio-osmosdr`. The offline test uses GNU Radio and NumPy. Live tools also need a desktop session and an accessible RTL-SDR dongle.

| Command | Purpose |
| --- | --- |
| `/usr/bin/python3 rfm69_packet_rx.py` | Spectrum, waterfall, demodulated scope, and decoded packets with CRC and sequence counters |

The earlier spectrum-only monitor is in [`old tests/`](<old tests/README.md>).

Close the first receiver before starting another so the dongle is available. The default carrier is 915 MHz. The SDR is centered at 914.7 MHz so the signal appears 300 kHz above the SDR's DC spike. For a dongle access error, close other SDR applications and use `rtl_test -t` to diagnose device access. For a Python import error, check `/usr/bin/python3 -c 'import gnuradio, numpy, osmosdr, PyQt5'`.

## Send text

Flash the Pico 2, open `pio device monitor -d rfm69_gfsk_tx --echo`, type a line and press Enter. The Pico sends `1010` idle until then. Lines over 30 characters are split across packets (128 maximum). Commands start with `/` (`/?` lists them).

## Signal and source map

- `rfm69_packet_rx.py` translates the 300 kHz IF to baseband, decimates 2 MS/s to 500 kS/s, then applies FM discrimination, DC removal, Gardner timing recovery, and binary slicing. `PacketDeframer` searches for normal or inverted sync and validates CRC before reporting a frame.
- `rfm69_gfsk_tx/src/main.cpp` handles serial commands and feeds the PIO FIFO. `src/rfm69.cpp` configures the radio over SPI using `include/config.h`. `src/packet.cpp` builds packets and returns 32-bit words. `src/dclk_tx.pio` clocks MSB-first NRZ data into the radio. See the [firmware notes](rfm69_gfsk_tx/README.md) for wiring, serial commands, and header generation.
- The bench link uses 50 kbps GFSK, 25 kHz deviation, and BT 0.5. Packet mode sends alternating idle until a serial line arrives, then four `AA` preamble bytes, sync `1A CF FC 1D`, one length byte, payload, and a big-endian CRC-16/CCITT-FALSE over length and payload. Payload starts with a big-endian 16-bit sequence number. Remaining payload bytes (up to 30) are text from the serial line. The firmware pads the frame to a whole 32-bit word with `AA`.

## Verify changes

Run the hardware-free receive regression after receiver or packet-format changes:

```bash
/usr/bin/python3 -B test_packet_rx.py
```

Expect the CRC check, the firmware API checks, and all five 22-packet cases to pass. The test compiles the firmware's `packet.cpp` for the PC (via `packet_host.cpp`, so it needs a C++ compiler) and runs its output through the actual demodulator and deframer with synthetic samples, seeded noise, and frequency offsets. On-air behavior, serial input handling in `main.cpp`, device access, and the GUI still need bench verification.

Build the Pico 2 firmware with `pio run -d rfm69_gfsk_tx -e pico2` after firmware edits. For a live packet check, use the Pico 2/RFM69HCW in packet mode with the RTL-SDR receiver and type a few lines, and check that each one appears in the receiver with an advancing sequence number.
