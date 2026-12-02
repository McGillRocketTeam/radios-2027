# Link block diagram: serial TX to packet RX

## Transmitter: Pico 2 + RFM69HCW (`rfm69_gfsk_tx/`)

```
 USB serial 115200
        |  a line of text + Enter
        v
 handle_char / handle_line   (main.cpp)    lines starting with '/' are commands
        |  packet_send()
        v
 line buffer (128 bytes) --> packet builder (packet.cpp)
        |                     AA x4 | sync | LEN | SEQ | up to 30 text bytes | CRC16 | pad
        |  32-bit words; 0xAAAAAAAA whenever there is nothing to send
        v
 PIO TX FIFO (8 words = 5.12 ms) --> PIO "dclk_tx" --DATA (GP22)--> RFM69 modulator --> antenna
                                         ^--------DCLK (GP21)------ GFSK 915 MHz, 50 kbps,
 CPU --SPI (configuration only)--> RFM69                            Fdev 25 kHz, BT 0.5
```

## Receiver: `rfm69_packet_rx.py`

```
 antenna
    |
    v
 RTL-SDR source            2 Msps complex, tuned to 914.7 MHz, gain 20 dB (adjustable)
    |
    +--> Spectrum display
    +--> Waterfall display
    |
    v    .------------------------- Rfm69Demod -------------------------.
 freq_xlating_fir_filter   shift +300 kHz -> 0, low-pass 80 kHz, / 4   -> 500 ksps complex
    |
 quadrature_demod          FM discriminator: +Fdev -> +1, -Fdev -> -1  -> 500 ksps float
    |
 dc_blocker (4000)         removes the crystal frequency offset
    |
    +--> Time scope ("FM demod (after DC block)")
    |
 symbol_sync (Gardner)     recovers the bit clock, 1 sample per bit    -> 50 ksps float
    |                      (soft symbols also go to a null sink)
 binary_slicer             > 0 -> 1, otherwise 0                       -> bits
    |    '--------------------------------------------------------------'
    v
 PacketDeframer            HUNT for sync -> read LEN, payload, CRC
    |
    +--> terminal: "[rx] OK seq=... text='...'"
    +--> GUI status line: OK / CRC fail / missed / last seq / last text
```

## Why each block is there

| Block | What it does | What goes wrong without it |
| --- | --- | --- |
| RTL-SDR source | Digitizes 2 MHz of spectrum. It tunes 300 kHz **below** the carrier. | Tuned on the carrier, the signal sits on the SDR's DC spike. |
| Spectrum, waterfall | Show the raw samples: signal at 915 MHz, spur at 914.7 MHz. Diagnostic only. | Nothing in the decode path changes. |
| Xlating FIR filter | Mixes the signal down to 0 Hz, keeps about ±80 kHz (the signal is ~100 kHz wide, plus crystal error), keeps 1 sample in 4: 10 samples per bit. | Noise from the whole 2 MHz reaches the demodulator. |
| Quadrature demod | FM discriminator. Phase change per sample is frequency, scaled so the two tones read ±1. | There are no bits to see: FSK carries data in frequency. |
| DC blocker | The two crystals never match, so the tones sit at ±Fdev + offset. The offset is the signal's average, and this subtracts it. | The slicer threshold is wrong. |
| Symbol sync | Gardner clock recovery. Picks one sample in the middle of each bit. The idle `1010` keeps it locked. | The Pico and PC bit clocks drift apart and bits slip. |
| Binary slicer | Turns each sample into a 0 or 1. | |
| PacketDeframer: HUNT | Shifts bits through a 32-bit register until it matches sync `1ACFFC1D` with at most 2 wrong bits. The inverted word is accepted too, and the bits are then flipped. | The receiver can't tell where bytes start. |
| PacketDeframer: BODY | Reads LEN (1-32, otherwise false sync), then payload and CRC-16/CCITT-FALSE. Counts good packets, CRC failures and gaps in the sequence number. | Corrupted packets look real. |

`Rfm69Demod` is a separate hier block so the GUI and `test_packet_rx.py` run the same chain.

## DC blocker length

The average must cover more than one packet. At the earlier length of 1000 samples (100 bits), it
followed the data: text with unequal 1s and 0s (spaces, `@`, `~`) shifted the threshold. In the offline
test that lost up to 4 of 22 packets with noise; 4000 samples decoded all 22 in each of the five cases.
The cost: after TX starts, allow a few tens of milliseconds of idle before the receiver is settled.
Data whitening on both ends would be the fix if payloads become binary or much longer.

## Display notes

The packet scope free-runs. One text packet lasts at most about 7 ms and the scope window is 4 ms,
so it shows part of a long packet. Idle looks like a regular wave, a packet like an irregular stretch.
