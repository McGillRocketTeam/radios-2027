#!/usr/bin/env python3
# RFM69 RX monitor: RTL-SDR -> frequency sink + waterfall (plain GNU Radio, no GRC).
# Python port of rfm69_rx_blinky.grc.

import signal
import sys

from PyQt5 import Qt
import sip

from gnuradio import gr, qtgui
from gnuradio.fft import window
import osmosdr


class rfm69_rx_blinky(gr.top_block, Qt.QWidget):
    def __init__(self):
        gr.top_block.__init__(self, "rfm69_rx_blinky", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("rfm69_rx_blinky")
        self.resize(1000, 1000)
        self.layout = Qt.QVBoxLayout(self)

        ##################################################
        # Variables
        ##################################################
        self.freq = freq = 915e6
        self.if_offset = if_offset = 300e3
        self.samp_rate = samp_rate = 2e6
        self.rf_gain = rf_gain = 20

        ##################################################
        # Blocks
        ##################################################
        self.rf_gain_ctl = Qt.QDoubleSpinBox()
        self.rf_gain_ctl.setPrefix("RF gain (dB): ")
        self.rf_gain_ctl.setRange(0, 49.6)
        self.rf_gain_ctl.setSingleStep(0.1)
        self.rf_gain_ctl.setValue(rf_gain)
        self.rf_gain_ctl.valueChanged.connect(self.set_rf_gain)
        self.layout.addWidget(self.rf_gain_ctl)

        self.src = osmosdr.source(args="numchan=1")
        self.src.set_sample_rate(samp_rate)
        self.src.set_center_freq(freq - if_offset, 0)
        self.src.set_freq_corr(0, 0)
        self.src.set_dc_offset_mode(0, 0)
        self.src.set_iq_balance_mode(0, 0)
        self.src.set_gain_mode(False, 0)
        self.src.set_gain(rf_gain, 0)
        self.src.set_if_gain(20, 0)
        self.src.set_bb_gain(20, 0)
        self.src.set_antenna('', 0)
        self.src.set_bandwidth(0, 0)

        self.freq_sink = qtgui.freq_sink_c(
            1024, window.WIN_BLACKMAN_hARRIS, freq - if_offset, samp_rate,
            "", 1, None)
        self.freq_sink.set_update_time(0.10)
        self.freq_sink.set_y_axis(-140, 10)
        self.freq_sink.set_y_label('Relative Gain', 'dB')
        self.freq_sink.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.freq_sink.enable_autoscale(False)
        self.freq_sink.enable_grid(False)
        self.freq_sink.set_fft_average(1.0)
        self.freq_sink.enable_axis_labels(True)
        self.freq_sink.enable_control_panel(False)
        self.freq_sink.set_fft_window_normalized(False)
        self.layout.addWidget(sip.wrapinstance(self.freq_sink.qwidget(), Qt.QWidget))

        self.waterfall_sink = qtgui.waterfall_sink_c(
            1024, window.WIN_FLATTOP, freq - if_offset, samp_rate, "", 1, None)
        self.waterfall_sink.set_update_time(0.10)
        self.waterfall_sink.enable_grid(False)
        self.waterfall_sink.enable_axis_labels(True)
        self.waterfall_sink.set_intensity_range(-140, 10)
        self.layout.addWidget(sip.wrapinstance(self.waterfall_sink.qwidget(), Qt.QWidget))

        ##################################################
        # Connections
        ##################################################
        self.connect((self.src, 0), (self.freq_sink, 0))
        self.connect((self.src, 0), (self.waterfall_sink, 0))

    def get_rf_gain(self):
        return self.rf_gain

    def set_rf_gain(self, rf_gain):
        self.rf_gain = rf_gain
        self.src.set_gain(rf_gain, 0)

    def get_freq(self):
        return self.freq

    def set_freq(self, freq):
        self.freq = freq
        self._retune()

    def get_if_offset(self):
        return self.if_offset

    def set_if_offset(self, if_offset):
        self.if_offset = if_offset
        self._retune()

    def _retune(self):
        fc = self.freq - self.if_offset
        self.src.set_center_freq(fc, 0)
        self.freq_sink.set_frequency_range(fc, self.samp_rate)
        self.waterfall_sink.set_frequency_range(fc, self.samp_rate)

    def get_samp_rate(self):
        return self.samp_rate

    def set_samp_rate(self, samp_rate):
        self.samp_rate = samp_rate
        self.src.set_sample_rate(samp_rate)
        self._retune()

    def closeEvent(self, event):
        self.stop()
        self.wait()
        event.accept()


def main():
    qapp = Qt.QApplication(sys.argv)
    tb = rfm69_rx_blinky()
    tb.start()
    tb.show()

    def sig_handler(sig=None, frame=None):
        tb.stop()
        tb.wait()
        Qt.QApplication.quit()

    signal.signal(signal.SIGINT, sig_handler)
    signal.signal(signal.SIGTERM, sig_handler)

    # Let Python handle signals while Qt's loop runs.
    timer = Qt.QTimer()
    timer.start(500)
    timer.timeout.connect(lambda: None)

    qapp.exec_()


if __name__ == '__main__':
    main()
            