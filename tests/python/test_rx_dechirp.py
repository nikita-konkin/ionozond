import os
import signal
import subprocess
import time
import sys
from types import SimpleNamespace

import numpy as np
import pytest
import echo_window
from lfs_info import read_header
import lfp_products
import rx_dechirp


class Writer(object):
    """A stand-in for python/echo_window.py that fails the way it is told to."""

    NoEchoError = echo_window.NoEchoError

    def __init__(self, error):
        self.error = error

    def write(self, lfs, into=None, full=False, check=False):
        raise self.error


class Recorder(object):
    """A stand-in for python/echo_window.py that remembers what it was asked,
    and reports its window as verified, or not."""

    NoEchoError = echo_window.NoEchoError

    def __init__(self, verified=True):
        self.asked = []
        self.checked = []
        self.verified = verified

    def write(self, lfs, into=None, full=False, check=False):
        self.asked.append(full)
        self.checked.append(check)
        problems = [] if self.verified else ["re-cut differs from the stored samples"]
        return {"status": "present", "target": into,
                "verification": (self.verified, problems, {})}


def quiet(_line):
    pass


def test_capture_is_kept_when_the_window_fails(capture):
    lfs = capture()
    writer = Writer(OSError("no space left on device %d" % len(lfs)))
    assert not rx_dechirp.cut_echo_window(lfs, lfs + ".h5", writer, quiet), "a capture was released although its echo window failed"


def test_capture_may_go_when_there_is_no_echo_to_keep(capture):
    lfs = capture()
    writer = Writer(echo_window.NoEchoError("silent sounding %s" % lfs))
    assert rx_dechirp.cut_echo_window(lfs, lfs + ".h5", writer, quiet), "a capture with nothing to keep was held back"


def test_capture_may_go_once_the_window_is_in_the_archive(capture):
    lfs = capture()
    _, _, archive = lfp_products.build_one(lfs, quiet=True, h5_archive_km=(0.0, 8000.0))
    assert rx_dechirp.cut_echo_window(lfs, archive, echo_window, quiet), "a capture was held back although its window was written"


def test_window_lands_in_the_archive(capture):
    lfs = capture()
    _, _, archive = lfp_products.build_one(lfs, quiet=True, h5_archive_km=(0.0, 8000.0))
    rx_dechirp.cut_echo_window(lfs, archive, echo_window, quiet)
    assert echo_window.is_sound(archive)[0], "the archive holds no readable echo window after the sounder cut one"


def test_sounder_asks_for_the_full_voltage_when_told(capture):
    lfs = capture()
    writer = Recorder()
    rx_dechirp.cut_echo_window(lfs, lfs + ".h5", writer, quiet, full=True)
    assert writer.asked == [True], "the sounder did not ask for the full voltage"


def test_sounder_asks_for_the_echo_window_by_default(capture):
    lfs = capture()
    writer = Recorder()
    rx_dechirp.cut_echo_window(lfs, lfs + ".h5", writer, quiet)
    assert writer.asked == [False], "the sounder asked for the full voltage unprompted"


def test_sounder_checks_the_window_before_releasing_the_capture(capture):
    lfs = capture()
    writer = Recorder()
    rx_dechirp.cut_echo_window(lfs, lfs + ".h5", writer, quiet)
    assert writer.checked == [True], "the sounder released a capture against a window it never checked"


def test_capture_is_kept_when_its_window_fails_the_check(capture):
    lfs = capture()
    assert not rx_dechirp.cut_echo_window(lfs, lfs + ".h5", Recorder(verified=False), quiet), "a capture was released against a window that failed verification"


def test_stream_epoch_finds_the_start_behind_jittery_probes():
    start = np.random.uniform(1.79e9, 1.80e9)
    sr = np.random.uniform(2e6, 20e6)
    lag = np.random.uniform(0.001, 0.004)
    size = np.cumsum(np.random.randint(1, 1 << 18, 5000)) * 2
    seen = start + size / 2.0 / sr + lag + np.random.exponential(0.01, size.size)
    k = np.random.randint(size.size)
    seen[k] = start + size[k] / 2.0 / sr + lag
    found = rx_dechirp.stream_epoch(list(zip(seen, size)), sr)
    assert abs(found - (start + lag)) < 1e-5, "stream start %.6f was not recovered as %.6f" % (start + lag, found)


def test_stream_epoch_refuses_an_empty_capture():
    with pytest.raises(ValueError):
        rx_dechirp.stream_epoch([], np.random.uniform(2e6, 20e6))


def test_capture_fraction_follows_the_bytes_on_disk():
    wanted = np.random.randint(10 ** 6, 10 ** 9)
    got = np.random.randint(0, wanted)
    assert abs(rx_dechirp.capture_fraction(2 * got, wanted) - got / float(wanted)) < 1e-12, "fraction did not follow the bytes written"


def test_capture_fraction_never_passes_one():
    wanted = np.random.randint(10 ** 6, 10 ** 9)
    assert rx_dechirp.capture_fraction(2 * wanted + np.random.randint(2, 10 ** 6), wanted) == 1.0, "fraction ran past a full capture"


def hackrf_capture(tmp_path, monkeypatch, capsys, measurement, legacy=False):
    """Run the stock backend against a virtual clock and a growing IQ capture."""
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(rx_dechirp.time, "time", lambda: clock.now)
    monkeypatch.setattr(rx_dechirp.time, "time_ns", lambda: round(clock.now * 1e9))
    monkeypatch.setattr(rx_dechirp.time, "sleep",
                        lambda seconds: setattr(clock, "now", round(clock.now + seconds, 6)))
    monkeypatch.setattr(signal, "signal", lambda *_: None)

    class Transfer:
        """Write one batch and advance the clock by its duration."""

        def __init__(self, cmd, **kwargs):
            self.path = cmd[cmd.index("-r") + 1]
            self.rate = int(cmd[cmd.index("-s") + 1])
            self.samples = int(cmd[cmd.index("-n") + 1])
            self.started = clock.now
            self.wrote = False
            transfers.append(self)

        def poll(self):
            if self.wrote:
                return 0
            with open(self.path, "wb") as fh:
                fh.write(b"\x01\x00" * self.samples)
            clock.now += self.samples / self.rate
            self.wrote = True
            return None

        def wait(self):
            return 0

    transfers = []
    monkeypatch.setattr(subprocess, "Popen", Transfer)
    state = tmp_path / "offset.json"
    if measurement is not None:
        state.write_text(measurement)
    config = tmp_path / "schedule.py"
    tx = dict(name="NIC5", lat=0, lon=0, rate=100e3, cf=12e6, chirpt=3, dur=0.01, rep=10)
    config.write_text("sample_rate = 25e6\ndec = 10\nsounders = %r\n" % [[tx]])
    archive = tmp_path / "archive"
    argv = ["rx_dechirp.py", "--hackrf", "--sample-rate", "2000000",
            "--config", str(config), "--outdir", str(archive), "--gpsdo-offset-file", str(state),
            "--hackrf-workdir", str(tmp_path / "scratch"), "--hackrf-lead", "0.25",
            "--no-sidecar", "--no-h5"]
    if legacy:
        argv.extend(("--time-from-usrp", "addr=10.0.0.2"))
        monkeypatch.setattr(rx_dechirp, "UsrpTime", lambda *_: SimpleNamespace(
            valid=True, now=lambda: clock.now + 0.25))
    monkeypatch.setattr(sys, "argv", argv)
    rc = rx_dechirp.main()
    path, = archive.rglob("*.lfs")
    header = read_header(path)
    output = capsys.readouterr().out
    warnings = [line.strip() for line in output.splitlines() if "host NTP clock" in line]
    timing = next(line.strip() for line in output.splitlines() if "stream start from" in line)
    return rc, header["start_epoch"], transfers[0].started, transfers[0].rate, timing, warnings


def test_hackrf_applies_a_fresh_gpsdo_offset_to_its_schedule_and_size_probes(tmp_path, monkeypatch, capsys):
    result = hackrf_capture(tmp_path, monkeypatch, capsys, '{"offset": 0.25, "measured_at": 999}')
    assert result == (0, 1013, 1012.5, 2_000_000, "timing   stream start from 1 size probes, -250 ms vs band entry", [])


@pytest.mark.parametrize("measurement", [None, '{"offset": 0.25, "measured_at": 99}'])
def test_hackrf_uses_ntp_and_warns_once_when_its_offset_is_unavailable(tmp_path, monkeypatch, capsys, measurement):
    result = hackrf_capture(tmp_path, monkeypatch, capsys, measurement)
    assert result == (0, 1003, 1002.75, 2_000_000, "timing   stream start from 1 size probes, -250 ms vs band entry",
                      ["*** GPSDO offset is unavailable or stale, so scheduling uses the host NTP clock"])


def test_hackrf_gives_the_explicit_usrp_connection_precedence_over_the_offset_file(tmp_path, monkeypatch, capsys):
    result = hackrf_capture(tmp_path, monkeypatch, capsys, None, legacy=True)
    assert result == (0, 1013, 1012.5, 2_000_000, "timing   stream start from 1 size probes, -250 ms vs band entry", [])


def growing(tmp_path, count):
    raw = str(tmp_path / "hackrf.cs8")
    np.random.randint(-128, 128, 2 * count).astype(np.int8).tofile(raw)
    return raw


def test_raw_dechirp_of_a_growing_file_matches_one_pass(tmp_path):
    sr, rate, dec = 2e6, np.random.uniform(5e4, 2e5), 50
    count = np.random.randint(200000, 400000)
    start = np.random.randint(0, 5000)
    want = (count - start) // dec - np.random.randint(5, 50)
    raw = growing(tmp_path, count)
    lfs = str(tmp_path / "live.lfs")
    live = rx_dechirp.RawDechirp(raw, lfs, b"h" * 512, sr, rate, dec, start, want, np.random.randint(1000, 30000))
    for size in sorted(np.random.randint(0, 2 * count, 40)):
        live.advance(int(size), False)
    live.advance(2 * count, True)
    live.close()
    x = np.fromfile(raw, dtype=np.int8).astype(np.float32).reshape(-1, 2)
    whole = rx_dechirp.Dechirper(sr, -sr / 2.0, rate, dec).feed((x[start:, 0] + 1j * x[start:, 1]).astype(np.complex64))[:want]
    assert np.abs(np.fromfile(lfs, dtype=np.complex64, offset=512) - whole).max() < 1e-3 * np.abs(whole).mean(), "the live dechirp did not match a single pass over the whole capture"


def test_raw_dechirp_stops_at_one_sounding(tmp_path):
    count = np.random.randint(100000, 200000)
    want = np.random.randint(100, count // 40)
    raw = growing(tmp_path, count)
    live = rx_dechirp.RawDechirp(raw, str(tmp_path / "live.lfs"), b"h" * 512, 2e6, 1e5, 20, 0, want, 4096)
    live.advance(2 * count, True)
    live.close()
    assert live.written() == want, "the live dechirp ran past one sounding"


def test_raw_dechirp_leaves_a_short_capture_short(tmp_path):
    count = np.random.randint(100000, 200000)
    raw = growing(tmp_path, count)
    live = rx_dechirp.RawDechirp(raw, str(tmp_path / "live.lfs"), b"h" * 512, 2e6, 1e5, 20, 0, count, 4096)
    live.advance(2 * count, True)
    live.close()
    assert live.written() < count, "a short capture was reported as a whole sounding"


def test_pps_latch_a_second_behind_the_gpsdo_counts_as_received():
    second = np.random.randint(1.7e9, 1.9e9)
    assert rx_dechirp.pps_latched(float(second) - 1e-7, float(second + 1)), "a PPS latched one second behind the GPSDO was refused"


def test_pps_latch_far_from_the_gpsdo_counts_as_missing():
    second = np.random.randint(1.7e9, 1.9e9)
    assert not rx_dechirp.pps_latched(float(np.random.uniform(0, 1e5)), float(second)), "a radio still counting from boot passed as PPS-locked"


def test_scratch_goes_to_the_first_writable_directory(tmp_path):
    memory, disk = tmp_path / "shm", tmp_path / "captures"
    memory.mkdir()
    disk.mkdir()
    assert rx_dechirp.scratch_dir((str(memory), str(disk))) == str(memory), "the capture did not go to the first writable directory"


def test_scratch_skips_a_directory_that_is_missing(tmp_path):
    disk = tmp_path / "captures"
    disk.mkdir()
    assert rx_dechirp.scratch_dir((str(tmp_path / "shm"), str(disk))) == str(disk), "the capture went to a directory that does not exist"


def test_scratch_falls_back_to_the_last_directory_when_none_exists(tmp_path):
    last = str(tmp_path / "captures")
    assert rx_dechirp.scratch_dir((str(tmp_path / "shm"), last)) == last, "the capture had no directory when none existed yet"


def ended():
    """The id of a process that has already exited."""
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def test_sweep_removes_the_capture_of_a_process_that_is_gone(tmp_path):
    raw = tmp_path / ("hackrf-%d.cs8" % ended())
    raw.write_bytes(os.urandom(97))
    rx_dechirp.sweep_scratch(str(tmp_path))
    assert not raw.exists(), "a capture left by a stopped process was not removed"


def test_sweep_removes_the_log_of_a_process_that_is_gone(tmp_path):
    chatter = tmp_path / ("hackrf-%d.log" % ended())
    chatter.write_text("fclose() done")
    rx_dechirp.sweep_scratch(str(tmp_path))
    assert not chatter.exists(), "a log left by a stopped process was not removed"


def test_sweep_keeps_the_capture_of_a_running_process(tmp_path):
    raw = tmp_path / ("hackrf-%d.cs8" % os.getpid())
    raw.write_bytes(os.urandom(53))
    rx_dechirp.sweep_scratch(str(tmp_path))
    assert raw.exists(), "the capture of a running process was removed"


def test_sweep_keeps_files_that_are_not_captures(tmp_path):
    other = tmp_path / "ad_mailbox_89128_shm"
    other.write_bytes(os.urandom(31))
    rx_dechirp.sweep_scratch(str(tmp_path))
    assert other.exists(), "a file that is not a capture was removed"


@pytest.mark.parametrize("duration", [125, 250])
def test_an_unset_sweep_start_keeps_the_old_window(duration):
    assert rx_dechirp.recording_window(23.5e6, 20e6, 100e3, duration) == (0, duration), "the legacy capture window changed"


@pytest.mark.parametrize("duration, expected", [(125, 65), (300, 200)])
def test_a_sweep_below_the_band_starts_later_and_records_only_the_overlap(duration, expected):
    assert rx_dechirp.recording_window(23.5e6, 20e6, 100e3, duration, 7.5e6) == (60, expected), "the window did not match the part of the sweep in the band"


@pytest.mark.parametrize("duration", [59, 60])
def test_a_band_at_or_above_the_sweep_end_is_refused(duration):
    with pytest.raises(ValueError, match="ends before reaching the receiver band") as error:
        rx_dechirp.recording_window(23.5e6, 20e6, 100e3, duration, 7.5e6)
    assert error.value, "a sweep with no usable overlap was not refused"


def test_a_sweep_start_above_the_band_bottom_is_refused():
    with pytest.raises(ValueError, match="starts above the bottom of the receiver band") as error:
        rx_dechirp.recording_window(23.5e6, 20e6, 100e3, 125, 14e6)
    assert error.value, "a sweep above the band bottom was not refused"


def test_the_next_capture_uses_band_entry_order_and_keeps_its_scheduled_slot():
    midnight = 1770163200
    shifted = {"name": "shifted", "rep": 300, "chirpt": 15}
    unshifted = {"name": "unshifted", "rep": 300, "chirpt": 90}
    windows = [(unshifted, 0, 125), (shifted, 60, 65)]
    assert rx_dechirp.pick_next(windows, now=midnight + 20) == (shifted, midnight + 15, midnight + 75, 65), "the next capture missed a sweep already in progress or lost its scheduled slot"


def test_the_capture_header_keeps_the_scheduled_slot_and_describes_the_recorded_band(tmp_path):
    station = {"name": "NIC2", "lat": 35, "lon": 34, "chirpt": 15,
               "cf": 23.5e6, "f0": 7.525e6, "dur": 125, "rate": 100e3, "rep": 300}
    cfg = {"rx_station": {"lat": 35, "lon": 34}}
    slot = 1770163215
    _, duration = rx_dechirp.recording_window(23.5e6, 20e6, 100e3, 125, station["f0"])
    path = tmp_path / "NIC2_20260204_000015.lfs"
    path.write_bytes(rx_dechirp.lfs_header(cfg, station, slot, 20e6, 625, False, duration))
    header = lfp_products.read_lfs_header(path)
    geo = lfp_products.geometry(header, 1024, 32000)
    assert (header["start_epoch"], geo["freq_min_mhz"], geo["freq_max_mhz"]) == (slot, 13.5, 20.025), "the header lost the scheduled time or the frequency span of the recording"



@pytest.mark.parametrize("backend", [rx_dechirp.run_live, rx_dechirp.run_hackrf])
def test_a_receiver_skips_an_unusable_band_without_starting_a_capture(backend, monkeypatch, tmp_path, capsys):
    def unexpected(*args, **kwargs):
        pytest.fail("the receiver attempted to start a capture outside the sweep")

    monkeypatch.setattr(rx_dechirp, "Radio", lambda *args: SimpleNamespace(sr=20e6, nbuf=3, spb=4096))
    monkeypatch.setattr(rx_dechirp, "Publication", lambda *args: SimpleNamespace(announce=lambda *args: None))
    monkeypatch.setattr(rx_dechirp, "capture_one", unexpected)
    monkeypatch.setattr(subprocess, "Popen", unexpected)
    monkeypatch.setattr(signal, "signal", lambda *args: None)
    station = {"name": "NIC2", "cf": 23.5e6, "f0": 7.5e6, "dur": 59, "rate": 100e3,
               "rep": 300, "chirpt": 15}
    monkeypatch.setattr(rx_dechirp, "pick_next", lambda *args, **kwargs: (station, 0))
    monkeypatch.setattr(rx_dechirp, "enough_disk", lambda *args: True)
    opts = SimpleNamespace(outdir=str(tmp_path), duration=0, no_gpsdo=True, threads=False,
                           hackrf_workdir=str(tmp_path), hackrf_gain=24, hackrf_vga=0,
                           hackrf_amp=False, count=1, min_free_gb=0)
    rc = backend(opts, {"sample_rate": 20e6, "dec": 625}, [station])
    refused = [line for line in capsys.readouterr().out.splitlines() if line.startswith("  *** NIC2:")]
    expected = (2, ["  *** NIC2: the sweep ends before reaching the receiver band."], [])
    assert (rc, refused, list(tmp_path.rglob("*.lfs"))) == expected, "the receiver did not report one refusal and skip the capture"


def stations():
    """The ZBook pair: NIC5 on the hour's tens, NIC3 five minutes twenty later."""
    nic3 = {"name": "NIC3", "rep": 600, "chirpt": 320}
    nic5 = {"name": "NIC5", "rep": 600, "chirpt": 0}
    return nic3, nic5


def test_a_slot_due_in_under_three_seconds_is_not_skipped():
    nic3, nic5 = stations()
    slot = 1796169600 + 600 * np.random.randint(1, 140)
    picked = rx_dechirp.pick_next([(nic3, 0, 250), (nic5, 0, 250)], now=slot - np.random.uniform(0.1, 2.9))
    assert picked[:2] == (nic5, slot), "a sounding due in under three seconds was skipped for the next transmitter"


def test_a_slot_passed_within_the_tolerance_is_joined_late():
    nic3, nic5 = stations()
    slot = 1796169600 + 600 * np.random.randint(1, 140)
    picked = rx_dechirp.pick_next([(nic3, 0, 250), (nic5, 0, 250)], now=slot + np.random.uniform(0.1, rx_dechirp.LATE_JOIN - 0.1))
    assert picked[:2] == (nic5, slot), "a sounding that began moments ago was skipped instead of joined late"


def test_a_slot_passed_beyond_the_tolerance_is_left_for_the_other_transmitter():
    nic3, nic5 = stations()
    slot = 1796169600 + 600 * np.random.randint(1, 140)
    picked = rx_dechirp.pick_next([(nic3, 0, 250), (nic5, 0, 250)], now=slot + rx_dechirp.LATE_JOIN + np.random.uniform(0.1, 300))
    assert picked[:2] == (nic3, slot + 320), "a sounding long past was still joined"


def test_a_slot_already_attempted_is_not_joined_again():
    nic3, nic5 = stations()
    slot = 1796169600 + 600 * np.random.randint(1, 140)
    picked = rx_dechirp.pick_next([(nic3, 0, 250), (nic5, 0, 250)], now=slot + np.random.uniform(0.1, 9.9), after_slots={"NIC5": slot})
    assert picked[:2] == (nic3, slot + 320), "a slot already captured was joined a second time"


def test_a_band_limited_slot_passed_within_the_tolerance_keeps_its_scheduled_slot():
    nic3, nic5 = stations()
    slot = 1796169600 + 600 * np.random.randint(1, 140)
    offset = np.random.uniform(20, 90)
    picked = rx_dechirp.pick_next([(nic3, 0, 250), (nic5, offset, 150)], now=slot + offset + np.random.uniform(0.1, 9.9))
    assert picked[:3] == (nic5, slot, slot + offset), "a band-limited sounding joined late lost its slot or its band entry"


def test_a_sounding_ahead_reads_as_seconds_away():
    slot = 1796169600 + np.random.uniform(0, 86400)
    wait = np.random.uniform(1, 500)
    assert rx_dechirp.countdown(slot, slot, slot - wait) == "%.0f s away" % wait, "a sounding ahead did not read as seconds away"


def test_a_sounding_joined_late_says_so():
    slot = 1796169600 + np.random.uniform(0, 86400)
    assert rx_dechirp.countdown(slot, slot, slot + 4.2) == "recording started 4 s ago, joining late", "a late sounding did not read as joined late"


def test_a_band_limited_sounding_in_progress_says_when_recording_begins():
    slot = 1796169600 + np.random.uniform(0, 86400)
    assert rx_dechirp.countdown(slot, slot + 60, slot + 20.3) == "slot began 20 s ago, recording in 40 s", "a sweep already in progress did not say when recording begins"


class Spec(object):
    """A stand-in for uhd.types.TimeSpec."""

    def __init__(self, secs):
        self.secs = secs

    def get_real_secs(self):
        return self.secs


class Command(object):
    """A stand-in for uhd.types.StreamCMD."""

    def __init__(self, mode):
        self.mode = mode
        self.stream_now = True
        self.time_spec = None


class Echo(object):
    """A receive streamer that plays one sweep echo from wherever it is told to start."""

    def __init__(self, sr, rate, slot, delay):
        self.sr, self.rate, self.slot, self.delay = sr, rate, slot, delay
        self.start = None
        self.sent = 0
        self.running = False

    def issue_stream_cmd(self, cmd):
        self.running = cmd.mode == "start"
        if self.running:
            self.start = time.time() if cmd.stream_now else cmd.time_spec.get_real_secs()

    def signal(self, first, count):
        t = (first + np.arange(count)) / self.sr - self.delay
        return np.exp(2j * np.pi * (-self.sr / 2 * t + self.rate * t * t / 2)).astype(np.complex64)

    def recv(self, buf, md, timeout):
        if not self.running:
            return 0
        count = buf.shape[1]
        buf[0, :] = self.signal(int(round((self.start - self.slot) * self.sr)) + self.sent, count)
        md.error_code = "none"
        md.has_time_spec = True
        md.time_spec = Spec(self.start + self.sent / self.sr)
        self.sent += count
        return count


def late(tmp_path, sr=2e5, dec=50, rate=1e4, dur=3.0):
    """Capture one sounding whose start passed a moment ago, and the same sounding dechirped from its slot."""
    slot = time.time() - np.random.uniform(0.2, 1.5)
    stream = Echo(sr, rate, slot, np.random.uniform(1e-3, 8e-3))
    uhd = SimpleNamespace(types=SimpleNamespace(StreamCMD=Command, TimeSpec=Spec, StreamMode=SimpleNamespace(start_cont="start", stop_cont="stop")))
    radio = SimpleNamespace(uhd=uhd, sr=sr, dec=dec, spb=4000, tune=lambda cf: None, offset=lambda: 0.0, authority="host", streamer=stream, pool=[np.zeros((1, 4000), dtype=np.complex64) for _ in range(4)], metadata=SimpleNamespace())
    station = {"name": "NIC5", "lat": 56.6, "lon": 47.9, "chirpt": 0, "cf": 17.5e6, "dur": dur, "rate": rate, "rep": 600}
    path = str(tmp_path / "NIC5_20261202_072000.lfs")
    result = rx_dechirp.capture_one(radio, SimpleNamespace(no_gap_fill=False, threads=0), {}, station, slot, slot, dur, path, quiet, {"now": False})
    whole = rx_dechirp.Dechirper(sr, -sr / 2.0, rate, dec).feed(stream.signal(0, int(sr * dur)))
    return result, np.fromfile(path, dtype=np.complex64, offset=rx_dechirp.LFS_TOTAL), whole


def test_a_late_capture_lines_up_with_one_that_started_on_time(tmp_path):
    result, data, whole = late(tmp_path)
    first = int(np.flatnonzero(data)[0])
    assert np.abs(data[first:] - whole[first:]).max() < 1e-3, "the late capture was dechirped against the wrong instant of the sweep"


def test_a_late_capture_leaves_the_missed_start_blank(tmp_path):
    result, data, whole = late(tmp_path)
    assert result["late"] > 0 and not np.any(data[:int(round(result["late"] * 2e5 / 50))]), "the missed start of a late capture was not left blank"


def test_a_late_capture_keeps_the_length_of_an_on_time_one(tmp_path):
    result, data, whole = late(tmp_path)
    assert data.size == whole.size, "the late capture did not keep the length of an on-time one"
