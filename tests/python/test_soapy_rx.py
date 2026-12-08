import json
import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest

from lfs_info import read_header
import rx_dechirp


class TimestampedDevice:
    """Play a chirp whose sample times can differ from the requested start."""

    def __init__(self):
        self.hardware_time = True
        self.timestamped = True
        self.timestamp_shift = 20
        self.sent = 0
        self.rate = 2000
        self.chirp_rate = 1000
        self.target = 1004_000_000_000
        self.closed = False

    def hasHardwareTime(self):
        return self.hardware_time

    def setSampleRate(self, direction, channel, rate):
        self.rate = rate

    def getSampleRate(self, direction, channel):
        return self.rate

    def setFrequency(self, direction, channel, frequency):
        self.frequency = frequency

    def setGain(self, direction, channel, gain):
        self.gain = gain

    def setAntenna(self, direction, channel, antenna):
        self.antenna = antenna

    def setupStream(self, direction, stream_format, channels):
        return object()

    def getStreamMTU(self, stream):
        return 200

    def setHardwareTime(self, time_ns):
        self.clock = time_ns

    def getSettingInfo(self):
        return []

    def getHardwareTime(self):
        return self.clock

    def activateStream(self, stream, flags=0, timeNs=0):
        return 0

    def signal(self, first, count):
        t = (first + np.arange(count)) / self.rate - 0.002
        return np.exp(2j * np.pi * (-self.rate / 2 * t + self.chirp_rate * t**2 / 2)).astype(np.complex64)

    def readStream(self, stream, buffers, count, timeoutUs):
        first = self.timestamp_shift + self.sent
        buffers[0][:count] = self.signal(first, count)
        if hasattr(self, "clock"):
            self.sent += count
        return SimpleNamespace(ret=count, flags=4 if self.timestamped else 0,
                               timeNs=self.target + round(first * 1e9 / self.rate))

    def deactivateStream(self, stream):
        return 0

    def closeStream(self, stream):
        self.closed = True


@pytest.fixture
def device(monkeypatch):
    fake = TimestampedDevice()
    module = SimpleNamespace(Device=lambda args: fake, SOAPY_SDR_RX=1,
                             SOAPY_SDR_CF32="CF32", SOAPY_SDR_HAS_TIME=4,
                             SOAPY_SDR_OVERFLOW=-4, SOAPY_SDR_TIMEOUT=-1,
                             errToStr=str)
    monkeypatch.setitem(sys.modules, "SoapySDR", module)
    return fake


def options(**overrides):
    settings = dict(soapy="driver=lime", gain=24, antenna="LNAW", spb=200,
                    buffers=3, gpsdo_offset_file="", no_gap_fill=False, threads=0)
    return SimpleNamespace(**(settings | overrides))


def capture(tmp_path, device):
    opts = options()
    radio = rx_dechirp.SoapyRadio(opts, {"sample_rate": device.rate, "dec": 10}, 12e6)
    slot = int(time.time()) + 2
    device.target = slot * 10**9
    path = tmp_path / "chirp.lfs"
    sounder = dict(name="test", lat=0, lon=0, rate=device.chirp_rate, cf=12e6,
                   chirpt=0, dur=1, rep=300)
    rx_dechirp.capture_one(radio, opts, {}, sounder, slot, slot, 1,
                           str(path), lambda _: None, {"now": False})
    return np.fromfile(path, dtype=np.complex64, offset=rx_dechirp.LFS_TOTAL)


@pytest.mark.parametrize("shift", [-20, 20])
def test_soapy_aligns_a_chirp_to_its_sample_timestamps(tmp_path, device, shift):
    device.timestamp_shift = shift
    data = capture(tmp_path, device)
    samples = device.signal(0, device.rate)
    samples[:max(0, shift)] = 0
    expected = rx_dechirp.Dechirper(device.rate, -device.rate / 2, device.chirp_rate, 10).feed(samples)
    np.testing.assert_allclose(data, expected, atol=1e-3)


def test_soapy_refuses_a_device_without_a_hardware_clock(device):
    device.hardware_time = False
    with pytest.raises(RuntimeError, match="driver=hackrf.*driver=hackrf-htime"):
        rx_dechirp.SoapyRadio(options(soapy="driver=hackrf"), {"sample_rate": 2000, "dec": 10}, 12e6)


def test_soapy_rejects_samples_without_the_timestamp_flag(tmp_path, device):
    device.timestamped = False
    with pytest.raises(RuntimeError, match="driver=lime has no receive timestamps"):
        capture(tmp_path, device)


class TriggeredDevice(TimestampedDevice):
    """Run the HTime clock independently of reads and release samples on its trigger."""

    def __init__(self):
        super().__init__()
        self.rate = 10_000_000
        self.timestamped = False
        self.timestamp_shift = 0
        self.now = 1000_000_000_000
        self.release_early = False
        self.settings = {key: "" for key in (
            "clkout_enable", "hw_sync_mode", "htime.clk_freq",
            "htime.mcu_clk_sync", "htime.divisor_next_pps",
            "htime.seconds_next_pps", "htime.trig_delay_next_pps",
            "htime.seconds_now", "htime.ticks_now")}

    def getSettingInfo(self):
        return [SimpleNamespace(key=key) for key in self.settings]

    def getHardwareTime(self):
        return self.now

    def readSetting(self, key):
        seconds, ns = divmod(self.now, 10**9)
        return str(seconds if key == "htime.seconds_now" else ns // 5)

    def writeSetting(self, key, value):
        self.settings[key] = value

    def activateStream(self, stream, flags=0, timeNs=0):
        self.target = (int(self.settings["htime.seconds_next_pps"]) * 10**9
                       + int(self.settings["htime.trig_delay_next_pps"]) * 5)
        return 0

    def readStream(self, stream, buffers, count, timeoutUs):
        if not self.release_early:
            self.now = max(self.now, self.target + 50_000_000)
        return super().readStream(stream, buffers, count, timeoutUs)


@pytest.fixture
def triggered_radio(device, monkeypatch):
    """Provide a trigger-capable device whose host clock advances without waiting."""
    fake = TriggeredDevice()
    monkeypatch.setattr(sys.modules["SoapySDR"], "Device", lambda args: fake)
    monkeypatch.setattr(rx_dechirp.time, "time_ns", lambda: fake.now)
    monkeypatch.setattr(rx_dechirp.time, "sleep",
                        lambda seconds: setattr(fake, "now", fake.now + round(seconds * 1e9)))
    radio = rx_dechirp.SoapyRadio(options(soapy="driver=hackrf-htime"),
                                 {"sample_rate": 10e6, "dec": 10}, 12e6)
    return radio, fake


def test_htime_dates_untimestamped_samples_from_the_armed_trigger(triggered_radio):
    radio, _ = triggered_radio
    with radio.receiving(1004_000_000_000, lambda _: None, {"now": False}):
        radio.recv(radio.pool[0], 2)
        radio.recv(radio.pool[0], 2)
        timestamp = radio.time_ns
    assert timestamp == 1003_500_020_000


def test_htime_refuses_samples_that_arrive_before_the_armed_trigger(triggered_radio):
    radio, fake = triggered_radio
    fake.release_early = True
    with radio.receiving(1004_000_000_000, lambda _: None, {"now": False}):
        with pytest.raises(RuntimeError, match="driver=hackrf-htime did not confirm"):
            radio.recv(radio.pool[0], 2)


def test_the_offset_file_contains_the_offset_and_measurement_time(tmp_path):
    path = tmp_path / "offset.json"
    rx_dechirp.write_gpsdo_offset(path, 0.001, 1000)
    assert json.loads(path.read_text()) == {"offset": 0.001, "measured_at": 1000}


def test_soapy_aligns_its_clock_with_a_fresh_gpsdo_offset(tmp_path, device, monkeypatch):
    path = tmp_path / "offset.json"
    path.write_text('{"offset": 0.001, "measured_at": 1000}')
    monkeypatch.setattr(rx_dechirp.time, "time_ns", lambda: 1002_000_000_000)
    radio = rx_dechirp.SoapyRadio(options(gpsdo_offset_file=path),
                                 {"sample_rate": 2000, "dec": 10}, 12e6)
    radio.refresh_offset(lambda _: None)
    with radio.receiving(1004_000_000_000, lambda _: None, {"now": False}):
        radio.recv(radio.pool[0], 2)
    assert device.clock == 1002_001_000_000


@pytest.mark.parametrize("contents", [None, '{"offset": 0.001, "measured_at": 99}', "broken"])
def test_soapy_warns_once_when_it_falls_back_to_ntp(tmp_path, device, monkeypatch, contents):
    path = tmp_path / "offset.json"
    if contents is not None:
        path.write_text(contents)
    monkeypatch.setattr(rx_dechirp.time, "time_ns", lambda: 1000_000_000_000)
    radio = rx_dechirp.SoapyRadio(options(gpsdo_offset_file=path),
                                 {"sample_rate": 2000, "dec": 10}, 12e6)
    logs = []
    radio.refresh_offset(logs.append)
    radio.refresh_offset(logs.append)
    assert logs == ["  *** GPSDO offset is unavailable or stale, so scheduling uses the host NTP clock"]


def test_the_live_n210_publishes_the_measurement_from_its_open_connection(tmp_path, monkeypatch):
    path = tmp_path / "offset.json"
    radio = rx_dechirp.Radio.__new__(rx_dechirp.Radio)
    radio.opts = options(gpsdo_offset_file=path)
    radio.usrp = SimpleNamespace(get_time_now=lambda: SimpleNamespace(get_real_secs=lambda: 1000.125))
    radio.authority = "radio"
    radio.gps_locked = lambda tries: True
    monkeypatch.setattr(rx_dechirp.time, "time", lambda: 1000.0)
    radio.offset(lambda _: None)
    assert json.loads(path.read_text()) == {"offset": 0.125, "measured_at": 1000.0}


def test_soapy_uses_the_shared_schedule_and_writes_the_instances_station_id(tmp_path, device, monkeypatch):
    import signal

    slot = int(time.time()) + 2
    device.target = slot * 10**9
    device.timestamp_shift = 0
    config = tmp_path / "schedule.py"
    sounder = dict(name="test", lat=0, lon=0, rate=device.chirp_rate, cf=12e6,
                   chirpt=slot % 300, dur=1, rep=300)
    config.write_text("sample_rate = 2000\ndec = 10\nsounders = %r\n" % [[sounder]])
    archive = tmp_path / "lime"
    monkeypatch.setattr(signal, "signal", lambda *_: None)
    monkeypatch.setattr(sys, "argv", [
        "rx_dechirp.py", "--soapy", "driver=lime", "--config", str(config),
        "--outdir", str(archive), "--station-id", "test-lime", "--min-free-gb", "0",
        "--no-sidecar", "--no-h5", "--threads", "0"])
    rc = rx_dechirp.main()
    path, = archive.rglob("*.lfs")
    header = read_header(str(path))
    assert (rc, header["rx_name"], header["start_epoch"]) == (0, "test-lime", slot)
