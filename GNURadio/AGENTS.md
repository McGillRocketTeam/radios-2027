# GNU Radio development

This folder supports packet and RF experiments for the [repository-wide radio design](../AGENTS.md).
Read [README.md](README.md) for entry points, setup, and verification commands.

- **Packet receive:** Keep live hardware and Qt setup in `run_gui()` in `rfm69_packet_rx.py`. Reuse `Rfm69Demod` and `PacketDeframer` in hardware-free checks. The demodulator has three stream outputs. Connect unused outputs to null sinks in tests.
- **Experiment data:** Prioritize packet outcomes, sequence gaps, and receiver settings that can be correlated with firmware logs and range-test runs. Keep collection usable without a waterfall display when extending the tools.
- **Packet format or RF settings:** Compare `rfm69_gfsk_tx/include/packet.h`, `src/packet.cpp` under that project, `include/config.h`, the Python receiver, and `test_packet_rx.py`. Check bit and byte order, length bounds, CRC coverage, and sample-rate/bitrate ratios. The fixture generates its own packets and shares receiver constants, so also compare with firmware when verifying a wire-format change.
- **Pico firmware or DCLK:** Read the [transmitter README](rfm69_gfsk_tx/README.md) for wiring and PIO behavior. Edit `rfm69_gfsk_tx/src/dclk_tx.pio` and let PlatformIO generate the ignored header during the build. Use a build-only check by default. The configured firmware starts transmitting on boot.
- **Optional spectrum diagnostics:** Review `rfm69_rx_blinky.py` and `rfm69_rx_blinky.grc` together when changing their shared SDR settings. Generate GRC Python into a temporary directory to protect the standalone monitor.
- **Before handing off:** Run the matching checks in [README.md](README.md). Review the diff for accidental generated-code changes. Report simulation, compilation, and live bench results separately.
