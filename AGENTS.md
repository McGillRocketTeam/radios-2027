# Radios 2027

The goal is to improve radio communication by making the link configurable and collecting enough data to explain which settings work under which conditions. Treat configuration, data collection, and analysis as one workflow. Make it possible to change a setting, confirm what each radio applied, capture the outcome, and reproduce the comparison.

## Design priorities

- **Configurable link.** Expose settings the hardware and firmware can support through the existing configuration and command paths. Keep defaults explicit. When a setting affects both ends, account for how they stay compatible and how an operator can tell if an update failed.
- **Collect useful evidence.** Capture as much useful data as timing, bandwidth, and storage allow. When changing an experiment or log, retain raw observations and their context where available. Relevant context includes run ID, timestamp or time base, radio role and settings, sequence number, RSSI, SNR, packet outcomes, and test conditions such as distance or antenna setup. Record units and distinguish unavailable measurements from zero. Keep logging overhead visible when it can affect the link under test.
- **Compare repeatable runs.** Keep captured data and derived results distinguishable. A successful receive gives signal metrics, while sequence gaps and receive failures help explain what dropped out of the sample. Evaluate link changes against the outcome that matters for the run, such as packet delivery, range, throughput, or latency.
- **Use bench tools for diagnosis.** GNU Radio provides an independent receive path for signal and packet experiments. The waterfall is optional and does not drive the system design. Favor configuration readback, packet outcomes, and machine-readable capture when deciding what to improve.

## Where to work

| Area | Starting point |
| --- | --- |
| Embedded radio system | [GroundStation/platformio.ini](GroundStation/platformio.ini) selects the build environment. Start at `GroundStation/src/main.cpp` and `src/variant/VariantFactory.cpp`, then follow the relevant variant. |
| Settings and commands | In `GroundStation/src/`, follow `commands/` and `datastore/` into `radios/`. Check command acknowledgments and how applied settings reach the operator or log. |
| Telemetry and consoles | In `GroundStation/src/`, see `telemetry/`, `core/LoggerGS.cpp`, and `core/ConsoleRouter_*.cpp`. For format changes, follow both the producer and the readers. |
| Range-test collection | Pair `GroundStation/src/variant/RangeTestGSVariant.cpp` with `RangeTestFCVariant.cpp`. The serial collection scripts `GroundStation/rangeTestCollect.py` and `rangesTestCollectMac.py` include firmware upload steps. Check their entry points before running them. |
| Range-test analysis | `RangeTestData/` contains recorded experiments and analysis scripts. Check the input schema and run assumptions before regenerating plots or summaries. |
| SDR and firmware bench experiments | Read [GNURadio/AGENTS.md](GNURadio/AGENTS.md) for packet receiver, simulation, and Pico 2 work. Verify protocol compatibility before sharing assumptions with the GroundStation radio path. |
| Bring-up examples | See [radio-bootcamp/readme.md](radio-bootcamp/readme.md) for basic hardware exercises. |

## Verification

- Build the affected PlatformIO environment with `pio run -d GroundStation -e <environment>` for GroundStation changes. For a change shared between range-test peers, build `RANGETEST_GS` and `RANGETEST_FC`.
- For changes to logging, telemetry, or analysis, trace a representative record from the producer through the collector into the analysis. Check field names, units, missing values, and compatibility with existing captures.
- Use the relevant hardware-free checks first. Report build, simulation, and live bench results separately, and document which settings and conditions each result covers.
