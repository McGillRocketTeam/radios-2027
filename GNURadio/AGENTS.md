# GNU Radio development

This folder supports packet and RF experiments for the [repository-wide radio design](../AGENTS.md).
Read [README.md](README.md) for entry points, setup, and verification commands, and [PACKET_RX.md](PACKET_RX.md) for the block diagrams.

- **Packet receive:** Keep live hardware and Qt setup in `run_gui()` in `rfm69_packet_rx.py`. Reuse `Rfm69Demod` and `PacketDeframer` in hardware-free checks. The demodulator has three stream outputs. Connect unused outputs to null sinks in tests.
- **Experiment data:** Prioritize packet outcomes, sequence gaps, and receiver settings that can be correlated with firmware logs and range-test runs. Keep collection usable without a waterfall display when extending the tools.
- **Packet format or RF settings:** Compare `rfm69_gfsk_tx/include/packet.h`, `src/packet.cpp` under that project, `include/config.h`, the Python receiver, and `test_packet_rx.py`. Check bit and byte order, length bounds, CRC coverage, and sample-rate/bitrate ratios. The test compiles the firmware `packet.cpp` on the PC, so keep that file free of Arduino and Pico headers.
- **Pico firmware or DCLK:** Read the [transmitter README](rfm69_gfsk_tx/README.md) for wiring and PIO behavior. Edit `rfm69_gfsk_tx/src/dclk_tx.pio` and let PlatformIO generate the ignored header during the build. Use a build-only check by default. The configured firmware starts transmitting on boot.
- **Old tests:** `old tests/` holds the retired spectrum-only monitor. Start from `rfm69_packet_rx.py` for receiver work.
- **Before handing off:** Run the matching checks in [README.md](README.md). Review the diff for accidental generated-code changes. Report simulation, compilation, and live bench results separately.
