# GNU Radio RFM69 bench tools

This folder provides a packet receiver, an offline regression test, and Pico 2 firmware for bench experiments with the RFM69HCW. The standalone spectrum and waterfall monitor is an optional diagnostic. See the [repository guide](../AGENTS.md) for how these tools fit into radio configuration, data collection, and analysis.

## Run

Commands below start in `GNURadio/`. On Arch/Omarchy, use system Python with GNU Radio 3.10, NumPy, PyQt5, and the `osmosdr` bindings from `gnuradio-osmosdr`. The offline test uses GNU Radio and NumPy. Live tools also need a desktop session and an accessible RTL-SDR dongle.

| Command | Purpose |
| --- | --- |
| `/usr/bin/python3 rfm69_rx_blinky.py` | Spectrum and waterfall with adjustable RF gain |
| `/usr/bin/python3 rfm69_packet_rx.py` | Spectrum, waterfall, demodulated scope, and decoded packets with CRC and sequence counters |
| `gnuradio-companion rfm69_rx_blinky.grc` | Open the editable monitor flowgraph. Use the temporary-output command below before launching generated Python. |

Close the first receiver before starting another so the dongle is available. The default carrier is 915 MHz. The SDR is centered at 914.7 MHz so the signal appears 300 kHz above the SDR's DC spike. For a dongle access error, close other SDR applications and use `rtl_test -t` to diagnose device access. For a Python import error, check `/usr/bin/python3 -c 'import gnuradio, numpy, osmosdr, PyQt5'`.

## Signal and source map

- `rfm69_packet_rx.py` translates the 300 kHz IF to baseband, decimates 2 MS/s to 500 kS/s, then applies FM discrimination, DC removal, Gardner timing recovery, and binary slicing. `PacketDeframer` searches for normal or inverted sync and validates CRC before reporting a frame.
- `rfm69_gfsk_tx/src/main.cpp` handles serial commands and feeds the PIO FIFO. `src/rfm69.cpp` configures the radio over SPI using `include/config.h`. `src/packet.cpp` builds packets and returns 32-bit words. `src/dclk_tx.pio` clocks MSB-first NRZ data into the radio. See the [firmware notes](rfm69_gfsk_tx/README.md) for wiring, serial commands, and header generation.
- The bench link uses 50 kbps GFSK, 25 kHz deviation, and BT 0.5. Packet mode sends alternating idle, four `AA` preamble bytes, sync `1A CF FC 1D`, one length byte, payload, and a big-endian CRC-16/CCITT-FALSE over length and payload. Payload starts with a big-endian 16-bit sequence number. Remaining payload bytes are test text. The firmware pads the frame to a whole 32-bit word with `AA`.

## Verify changes

Run the hardware-free receive regression after receiver or packet-format changes:

```bash
/usr/bin/python3 -B test_packet_rx.py
```

Expect the CRC check and all five 8-packet cases to pass. The test exercises the actual demodulator and deframer with synthetic samples, seeded noise, and frequency offsets. It uses a Python transmitter fixture, so it leaves on-air compatibility, device access, and GUI behavior for bench verification.

Compile the monitor flowgraph after GRC edits:

```bash
grc_out=$(mktemp -d)
QT_QPA_PLATFORM=offscreen grcc -o "$grc_out" rfm69_rx_blinky.grc
```

With the dongle available, `/usr/bin/python3 "$grc_out/rfm69_rx_blinky.py"` runs the generated monitor. Keeping generated code in the temporary directory protects the maintained Python monitor.

Build the Pico 2 firmware with `pio run -d rfm69_gfsk_tx -e pico2` after firmware edits. For a live packet check, use the Pico 2/RFM69HCW in packet mode with the RTL-SDR receiver and look for increasing `OK` counts and advancing sequence numbers. Check the reported text against `rfm69_gfsk_tx/src/packet.cpp` because the offline fixture uses its own text.
