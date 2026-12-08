#!/usr/bin/env python3
"""Dechirp a sounding and write it as .lfs -- the core of chirpsounder1.

    python3 rx_dechirp.py --self-test              # no radio needed
    python3 rx_dechirp.py --from-raw cap.c64 --t0 ...
    sudo python3 rx_dechirp.py --config /tmp/out/chirp_config.py

This is a port of gr-juha's juha::chirp_downconvert onto plain Python 3,
numpy and python3-uhd -- no GNU Radio, no out-of-tree C++ module. The
original's implementation body was not in the recovered backup, so the
algorithm here is reconstructed from the block's declarations, from
chirp.py's use of it, and from the geometry the console independently
verifies.

The algorithm
-------------
The receiver tunes to `cf` and samples at `sr`, so baseband spans
cf +- sr/2. chirp.py calls set_chirp_par(-sr/2, rate): the replica starts at
the bottom of that span and sweeps upward at `rate` Hz/s. Over `dur` seconds
it covers dur*rate Hz, which for the standard schedule equals sr exactly --
250 s x 100 kHz/s = 25 MHz -- so the sweep is 7.5 to 32.5 MHz for cf = 20 MHz.

Dechirping multiplies by the conjugate replica:

    y[n] = x[n] * conj(exp(2j*pi*(f0*t + rate*t^2/2))),   t = n/sr

An echo delayed by tau then sits at a constant beat frequency of -rate*tau.
Negative, because a late arrival is below the replica -- which is why the
console reverses the spectrum so its rows ascend with delay.

Decimation is a boxcar mean of `dec` samples, not a filter: the original
block's add_and_advance_phasor(a, mean) accumulates and averages. Cheap, and
cheapness is the point -- this has to keep up with 25 MS/s on a laptop.

Phase is generated from a lookup table, as the original did with its sintab,
because a complex exponential over 25e6 points per second is far too slow.
"""

import argparse
import calendar
from contextlib import contextmanager, nullcontext
import json
import math
import os
import queue
import re
import shutil
import struct
import sys
import tempfile
import threading
import time

try:
    import numpy as np
except ImportError:
    sys.stderr.write("numpy is missing:  sudo apt-get install -y python3-numpy\n")
    sys.exit(2)


# The HackRF One ADC ceiling. The USRP path can go higher, but a capture that
# exceeds this cannot be done by hackrf_transfer at all, so the HackRF backend
# refuses it instead of failing halfway through a sounding.
HACKRF_MAX_RATE = 20e6
AUTO_BAND_MARGIN = 2e6
LATE_JOIN = 10.0
START_LEAD = 0.5
GPSDO_OFFSET_MAX_AGE = 900
NS_PER_SECOND = 10 ** 9
HTIME_RATE = 10e6


# ---------------------------------------------------------------- .lfs header

# Byte-exact, from src/lfs_header.h, itself verified field by field against
# real captures. The C++ writer in gr-juha is the only producer that ever
# reached disk, so 1.0 / 498 is the only variant in the wild -- the Python
# lfs_header.py in the backup declares 1.1 / 512 but never packs anything.
LFS_STRUCT = "<4sf4sH64sff64sff7HIIIHIIiiIIHII292s"
LFS_FORMAT_VER = 1.0
LFS_HEADER_SIZE = 498         # what the field says; the header occupies 512
LFS_TOTAL = 512

DAYS_FROM_MONTH_START = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]

# The reserved field is not blank. Every capture in the archive carries eight
# ASCII '0' characters followed by NULs -- checked across captures from several
# days. Reproduced so files from this writer are byte-identical to the ones the
# original produced.
RESERVED = b"0" * 8 + b"\0" * 284


def day_number(year, month, day):
    """Day of the year.

    The original adds a leap day whenever the year is a leap year, including
    for January and February, which is wrong for those two months. Nothing
    reads the field -- the console parses it and never uses it -- so this
    computes it correctly rather than reproducing the error.
    """
    leap = (year % 4 == 0 and year % 100 != 0) or (year % 400 == 0)
    n = DAYS_FROM_MONTH_START[month - 1] + day
    if leap and month > 2:
        n += 1
    return n


def pack_lfs_header(tx_name, tx_lat, tx_lon, rx_name, rx_lat, rx_lon,
                    start_epoch, chirpt, cf, dur, rate, rep, rmin, rmax,
                    dec, sample_rate, whiten, whiten_len, whiten_n):
    t = time.gmtime(start_epoch)
    reserved = RESERVED
    if dur != int(dur):
        reserved = RESERVED[:8] + struct.pack("<4sd", b"DURS", dur) + RESERVED[20:]
    raw = struct.pack(
        LFS_STRUCT,
        b"LFSG", LFS_FORMAT_VER, b"fmt ", LFS_HEADER_SIZE,
        tx_name.encode("latin-1")[:64], float(tx_lat), float(tx_lon),
        rx_name.encode("latin-1")[:64], float(rx_lat), float(rx_lon),
        t.tm_year, day_number(t.tm_year, t.tm_mon, t.tm_mday),
        t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec,
        int(start_epoch), int(chirpt), int(cf), int(dur), int(rate), int(rep),
        int(rmin), int(rmax), int(dec), int(sample_rate),
        1 if whiten else 0, int(whiten_len), int(whiten_n), reserved)
    assert len(raw) == LFS_TOTAL, len(raw)
    return raw


def md_secs(metadata):
    """Seconds from a UHD rx_metadata, or None when it carries no timestamp.

    The python binding exposes time_spec as a TimeSpec with get_real_secs();
    has_time_spec tells whether it means anything. Written defensively because
    a missing timestamp must disable gap filling, never crash a sounding.
    """
    try:
        if not getattr(metadata, "has_time_spec", False):
            return None
        return float(metadata.time_spec.get_real_secs())
    except Exception:
        return None


# ---------------------------------------------------------------- whitening

# scipy's FFT keeps complex64 where numpy promotes to complex128, which is
# most of a factor of two, and it can spread one batch over several threads.
# Whitening is only affordable at 25 MS/s with it: measured 140 MS/s against
# numpy's 77 on the same machine, and the laptop is about four times slower
# than that.
try:
    from scipy import fft as _scipy_fft
except ImportError:
    _scipy_fft = None


def _fft_rows(blocks, workers):
    if _scipy_fft is not None:
        return _scipy_fft.fft(blocks, axis=1, workers=workers)
    return np.fft.fft(blocks, axis=1)


def _ifft_rows(spec, workers):
    if _scipy_fft is not None:
        return _scipy_fft.ifft(spec, axis=1, workers=workers)
    return np.fft.ifft(spec, axis=1)


class Whitener:
    """Flatten the noise floor ahead of the dechirp.

    gr-juha ran juha::whiten(nfft, navg) before the downconvert, and the
    archive was recorded with it on -- whiten=1, whiten_len=8192,
    whiten_n=30000. Its implementation is NOT in the recovered backup: only a
    stock GNU Radio header with no description. So this is a reconstruction
    from the two parameter names and the one sentence the operators' own
    analysis script gives it, "the amplitude domain adaptive filter before
    chirp downconversion", plus what that filter has to do to be useful.

    Each bin is divided by the running RMS of that bin, so a strong broadcast
    carrier contributes one bin at unit amplitude instead of a spike the
    dechirp smears across the whole delay axis.

    The running estimate is updated once per chunk rather than once per block.
    With navg = 30000 blocks of 8192 the average spans about ten seconds, over
    which a hundred-odd blocks change it by nothing measurable -- and it makes
    the whole operation a batched array expression instead of a Python loop.
    """

    def __init__(self, nfft, navg, workers=1, est_rows=32):
        self.nfft = int(nfft)
        self.navg = max(1.0, float(navg))
        self.workers = max(1, int(workers))
        self.est_rows = max(1, int(est_rows))
        self.mean_power = None
        self.mean_power_sqrt = np.empty(self.nfft, dtype=np.float64)
        self._gain = None
        self.carry = np.empty(0, dtype=np.complex64)

    def feed(self, chunk):
        if len(self.carry):
            chunk = np.concatenate((self.carry, chunk))
        whole = (len(chunk) // self.nfft) * self.nfft
        self.carry = chunk[whole:].copy()
        if whole == 0:
            return np.empty(0, dtype=np.complex64)

        blocks = chunk[:whole].reshape(-1, self.nfft)
        spec = _fft_rows(blocks, self.workers)
        rows = blocks.shape[0]

        # Squared in float32 and accumulated in float64. Converting the whole
        # block to float64 first is the obvious way to write this and it cost
        # more than both transforms put together -- two full-size temporaries
        # per chunk, where the reduction needs the width and the elementwise
        # square does not.
        #
        # And only every stride'th row feeds the estimate. Measured, the power
        # reduction was a quarter of the whole cost of whitening, and it is a
        # quarter spent on precision the filter cannot use: with navg = 30000
        # the running average spans about ten seconds, so beta is around 0.004
        # and the variance of a single update is suppressed by that regardless
        # of whether 122 rows went into it or 30.
        if self.mean_power is None:
            # Cold start is the exception: nothing is smoothing it yet, so the
            # first estimate is worth paying full price for. Once per capture.
            self.mean_power = np.mean(spec.real ** 2 + spec.imag ** 2, axis=0,
                                      dtype=np.float64)
        else:
            stride = max(1, rows // self.est_rows)
            sub = spec[::stride]
            power = np.mean(sub.real ** 2 + sub.imag ** 2, axis=0,
                            dtype=np.float64)
            # beta tracks rows received, not rows sampled: the filter should
            # follow the channel at the rate the channel arrives.
            beta = min(1.0, rows / self.navg)
            self.mean_power += beta * (power - self.mean_power)

        if self._gain is None or len(self._gain) != self.nfft:
            self._gain = np.empty(self.nfft, dtype=np.float32)
        np.sqrt(self.mean_power, out=self.mean_power_sqrt)
        np.copyto(self._gain, self.mean_power_sqrt, casting="unsafe")
        self._gain[self._gain <= 0.0] = 1.0

        np.divide(spec, self._gain, out=spec)
        out = _ifft_rows(spec, self.workers).ravel()
        return out.astype(np.complex64, copy=False)


def make_whitener(cfg, opts):
    """Build the whitener the config asks for, or None.

    Refuses to run without scipy: numpy promotes complex64 to complex128 for
    every transform, which measured 77 MS/s against scipy's 140 on the same
    machine. Below 25 MS/s the sounder drops samples, and a whitened capture
    with holes in it is worse than an unwhitened one.
    """
    if not cfg.get("whiten", False):
        return None
    nfft = int(cfg.get("whiten_len", 8192))
    navg = int(cfg.get("whiten_n", 30000))
    if _scipy_fft is None:
        raise RuntimeError(
            "whiten=1 needs scipy:  sudo apt-get install -y python3-scipy"
            "  (or set whiten=0 in the config)")
    return Whitener(nfft, navg, workers=getattr(opts, "fft_workers", 2))


# ---------------------------------------------------------------- the dechirp

class Dechirper:
    """Streaming dechirp and boxcar decimation.

    Feed it chunks in order; it returns decimated output and carries the
    remainder across chunk boundaries.
    """

    # 8192, as the original's "#define TABL 8192". Phase quantisation of one
    # part in 8192 puts its spurs around -78 dBc, far below any HF noise floor,
    # and a 64 kB table stays in cache where a larger one would not -- which
    # matters more here, since this loop is memory-bound.
    TABLE_SIZE = 8192

    def __init__(self, sr, f0, rate, dec, start=0):
        self.sr = float(sr)
        self.f0 = float(f0)
        self.rate = float(rate)
        self.dec = int(dec)
        self.n = int(start)              # absolute sample index since t0
        self.carry = np.empty(0, dtype=np.complex64)

        # Conjugate replica, one turn. Looking this up beats evaluating a
        # complex exponential 25 million times a second by a wide margin.
        k = np.arange(self.TABLE_SIZE, dtype=np.float64)
        self.table = np.exp(-2j * np.pi * k / self.TABLE_SIZE).astype(np.complex64)

        self._cache = {}
        self._work = None
        self._idx = None
        self._gain = None

    def _local(self, length):
        """Per-chunk constants and scratch, built once per distinct length.

        The table scaling is folded into these arrays rather than applied to
        the phase afterwards: a separate multiply over a million float64s is a
        whole pass through memory for nothing.

        Keyed by length rather than holding one set, because the whitener ahead
        of this buffers to whole FFT blocks and so hands over two alternating
        sizes. One set would be rebuilt on every single chunk.
        """
        entry = self._cache.get(length)
        if entry is None:
            m = np.arange(length, dtype=np.float64)
            dt = m / self.sr
            entry = {
                "dt": dt * self.TABLE_SIZE,
                "dt2": (0.5 * self.rate * dt * dt) * self.TABLE_SIZE,
                "work": np.empty(length, dtype=np.float64),
                "idx": np.empty(length, dtype=np.int64),
                "gain": np.empty(length, dtype=np.complex64),
            }
            self._cache[length] = entry
        self._work = entry["work"]
        self._idx = entry["idx"]
        self._gain = entry["gain"]
        return entry["dt"], entry["dt2"]

    def phase_turns(self, length):
        """Replica phase for `length` samples from here, in table units.

        Split as a block constant plus local terms so the arithmetic stays in
        the thousands rather than the billions. Over a 250 s sounding the
        absolute phase reaches ~3e9 turns; this keeps six more digits of margin
        and is the same recurrence the C++ block used.
        """
        dt, dt2 = self._local(length)
        t0 = self.n / self.sr
        c0 = self.f0 * t0 + 0.5 * self.rate * t0 * t0
        # dt already carries both the 1/sr and the table scaling, so c1 stays
        # in Hz -- the instantaneous frequency at the start of this block.
        c1 = self.f0 + self.rate * t0
        work = self._work
        np.multiply(dt, c1, out=work)
        np.add(work, dt2, out=work)
        work += (c0 - math.floor(c0)) * self.TABLE_SIZE
        return work

    def feed(self, chunk):
        """Dechirp and decimate one chunk. Returns whatever completed.

        Everything is written into buffers that persist between calls. At
        25 MS/s each temporary is eight megabytes, and allocating three of them
        per block costs more than the arithmetic does.
        """
        length = len(chunk)
        if length == 0:
            return np.empty(0, dtype=np.complex64)

        units = self.phase_turns(length)
        np.copyto(self._idx, units, casting="unsafe")   # truncate, no new array
        self._idx &= self.TABLE_SIZE - 1
        np.take(self.table, self._idx, out=self._gain)
        np.multiply(chunk, self._gain, out=self._gain)
        self.n += length

        mixed = self._gain
        if len(self.carry):
            # Only happens when the chunk length is not a multiple of dec.
            # Choosing spb as a multiple avoids this copy entirely.
            mixed = np.concatenate((self.carry, mixed))
        whole = (len(mixed) // self.dec) * self.dec
        self.carry = mixed[whole:].copy()
        if whole == 0:
            return np.empty(0, dtype=np.complex64)
        return mixed[:whole].reshape(-1, self.dec).mean(axis=1)


# ---------------------------------------------------------------- config file

class ConfigError(Exception):
    pass


def load_config(path):
    """Read the console's generated chirp_config.py without executing it."""
    import ast
    with open(path, "r", encoding="utf-8") as fh:
        raw = fh.read()

    if not raw.strip():
        raise ConfigError(
            "%s is empty (%d bytes)."
            "\nThe console truncates this file when it starts and rewrites it"
            "\nwhen you press START, so an empty one means START never wrote"
            "\nit. Look in the console log for \"Error writing configuration"
            "\nfile\"." % (path, len(raw)))
    try:
        tree = ast.parse(raw, filename=path)
    except SyntaxError as exc:
        raise ConfigError(
            "%s is not valid Python: %s at line %s"
            "\n    %s"
            "\nA bare \"tb =\" does this; see DSCHIRP_FIX_EMPTY_TB."
            % (path, exc.msg, exc.lineno, (exc.text or "").rstrip()))
    cfg = {}
    not_literal = []
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        try:
            cfg[target.id] = ast.literal_eval(node.value)
        except (ValueError, SyntaxError):
            # if_rate is an expression and is derived below. Anything else
            # that is not a literal is remembered, because "the key is
            # missing" and "the key is there and unreadable" are different
            # faults with the same symptom.
            not_literal.append(target.id)
    if "sample_rate" in cfg and "dec" in cfg:
        cfg["if_rate"] = cfg["sample_rate"] / cfg["dec"]
    if "sounders" not in cfg:
        if "sounders" in not_literal:
            # Seen for real the first time a second station was added. Two
            # entries written one per line inside the brackets are joined by
            # Python into [a][b] -- a subscript, which parses but is not a
            # literal -- so the key vanished, and the message below named
            # every other key in the file while pointing at nothing.
            raise ConfigError(
                "%s defines 'sounders', but it is not a literal list."
                "\nAlmost always a missing comma between stations: two of them"
                "\nmust read [[...]],[[...]] and not [[...]] [[...]]."
                "\nThis console wrote it; rebuild it and press START again."
                % path)
        raise ConfigError(
            "%s has no 'sounders'. It does define: %s"
            % (path, ", ".join(sorted(cfg)) or "(nothing at all)"))
    return cfg


def all_sounders(cfg):
    out = []
    for thread in cfg.get("sounders", []):
        for sounder in thread:
            out.append(sounder)
    return out


# The console's FFT_COUNT_LIST, ascending, so fft_count_index 5 is 16384.
FFT_COUNT_LIST = [512 << i for i in range(8)]


def product_grid(cfg, sounder, pad_default, overlap_default):
    """FFT length and picture detail for one station's sidecar.

    The station's own when the schedule gives them, otherwise the parameters
    dialog's. Separate per station because the FFT length fixes the shape of
    a cell -- rate*N/if_rate of sweep by if_rate/(rate*N) of delay -- and no
    one length suits 100 and 500 kHz/s: 16384 points is 41 kHz x 7.3 km at
    100 but 205 kHz x 1.5 km at 500, which also stretches the speckle filter
    to 1.8 MHz of sweep.

    Before this, fft_count_index was not read here at all: every sidecar was
    built at 16384 whatever the dialog said.
    """
    try:
        index = int(cfg.get("fft_count_index", 5))
        general = FFT_COUNT_LIST[index] if 0 <= index < len(FFT_COUNT_LIST)             else 16384
    except (TypeError, ValueError):
        general = 16384
    try:
        fft = int(sounder.get("fft_count") or general)
    except (TypeError, ValueError):
        fft = general
    if fft not in FFT_COUNT_LIST:
        fft = general
    pad = int(sounder.get("iono_pad") or cfg.get("iono_pad", pad_default) or 1)
    overlap = int(sounder.get("iono_overlap")
                  or cfg.get("iono_overlap", overlap_default) or 1)
    return fft, max(1, pad), max(1, overlap)


def recording_window(cf, sr, rate, duration, f0=None):
    """Return the offset and length in seconds of the usable capture."""
    if not f0:
        offset, length = 0.0, duration
    else:
        bottom = cf - sr / 2.0
        if f0 > bottom:
            raise ValueError("the sweep starts above the bottom of the receiver band")
        if not math.isfinite(f0) or not math.isfinite(rate) or rate <= 0:
            raise ValueError("the sweep start must be finite and the sweep rate must be positive and finite")
        offset = (bottom - f0) / rate
        length = min(duration - offset, sr / rate)
    if not 0 < length < math.inf:
        raise ValueError("the sweep ends before reaching the receiver band")
    return offset, length


def auto_centre(f0, sr, sweep_end, echo_top=None, margin=AUTO_BAND_MARGIN):
    """Choose a centre in whole Hz from the previous echo top."""
    default = math.ceil(f0 + sr / 2)
    if echo_top is None:
        return default
    highest = max(default, math.floor(sweep_end - sr / 2))
    target = math.ceil(echo_top + margin - sr / 2)
    return min(highest, max(default, target))


def auto_band_settings(sounder):
    """Read the sweep limits and echo margin in Hz."""
    f0 = sounder.get("f0")
    rate, duration = sounder["rate"], sounder["dur"]
    margin = sounder.get("auto_band_margin", AUTO_BAND_MARGIN)
    if not isinstance(f0, (int, float)) or not 0 < f0 < math.inf:
        raise ValueError("cf='auto' requires a positive finite f0 in Hz")
    if not (0 < rate < math.inf and 0 < duration < math.inf):
        raise ValueError("cf='auto' requires a positive finite rate and duration")
    if not isinstance(margin, (int, float)) or not 0 <= margin < math.inf:
        raise ValueError("auto_band_margin must be nonnegative and finite (Hz)")
    return f0, f0 + duration * rate, margin


def recording_windows(sounders, sr, duration_override, log):
    """Calculate the recording window for each usable sounder."""
    windows = []
    for s in sounders:
        try:
            cf = s["cf"]
            if cf == "auto":
                f0, sweep_end, _ = auto_band_settings(s)
                cf = auto_centre(f0, sr, sweep_end)
            offset, duration = recording_window(cf, sr, s["rate"], s["dur"], s.get("f0"))
        except ValueError as exc:
            log("  *** %s: %s." % (s["name"], exc))
            continue
        if duration_override:
            duration = min(duration, duration_override) if s.get("f0") else duration_override
        windows.append((s, offset, duration))
    return windows


def determine_next(rep, chirpt, now=None, lead=3):
    """Next chirp start, as unix time. Port of chirp.py's determineNext.

    A slot is due when it lies at least `lead` seconds ahead; a negative lead
    admits one that began that many seconds ago.
    """
    if now is None:
        now = time.time()
    tnow = time.gmtime(now)
    midnight = calendar.timegm((tnow.tm_year, tnow.tm_mon, tnow.tm_mday,
                                0, 0, 0, 0, 0, 0))
    t0 = midnight + chirpt
    while t0 - now < lead:
        t0 += rep
    return t0


# ---------------------------------------------------------------- self test

def self_test():
    """Verify the dechirp against a synthetic echo of known delay.

    A signal delayed by tau must land at a beat frequency of exactly
    -rate*tau. That single relation is what turns the output spectrum into a
    delay axis, so if it holds the dechirp is right.
    """
    print("=" * 66)
    print(" self test: synthetic chirp, no radio")
    print("=" * 66)

    sr, rate, dec, dur = 1e6, 100e3, 25, 2.0
    f0 = -sr / 2.0
    ok = True

    for delay_ms in (0.0, 2.0, 8.9, 20.0):
        tau = delay_ms / 1000.0
        n = int(sr * dur)

        # The received signal: the same sweep, tau late.
        t = np.arange(n, dtype=np.float64) / sr
        td = t - tau
        phase = f0 * td + 0.5 * rate * td * td
        x = np.exp(2j * np.pi * (phase - np.floor(phase))).astype(np.complex64)

        d = Dechirper(sr, f0, rate, dec)
        out = []
        pos = 0
        while pos < n:                      # feed in uneven chunks on purpose,
            step = 100003 if pos % 2 == 0 else 65536   # to exercise the carry
            out.append(d.feed(x[pos:pos + step]))
            pos += step
        y = np.concatenate(out)

        if_rate = sr / dec
        spec = np.abs(np.fft.fftshift(np.fft.fft(y * np.hanning(len(y)))))
        freqs = np.fft.fftshift(np.fft.fftfreq(len(y), 1.0 / if_rate))
        measured = freqs[int(np.argmax(spec))]
        expected = -rate * tau

        # One FFT bin is if_rate/len(y); allow two.
        tolerance = 2.0 * if_rate / len(y)
        good = abs(measured - expected) <= tolerance
        ok = ok and good
        print("  delay %5.1f ms -> beat %+9.2f Hz  (expected %+9.2f, tol %.2f)  %s"
              % (delay_ms, measured, expected, tolerance, "ok" if good else "FAIL"))

    # Delay resolution the real schedule gives: sr/dec spans +-if_rate/2 of
    # beat, which is +-if_rate/(2*rate) of delay.
    print()
    print("  With the live schedule (25 MS/s, dec 625, 100 kHz/s):")
    print("    output rate      %.0f Hz" % (25e6 / 625))
    print("    delay span       +-%.3f s  =  +-%.0f km group path"
          % ((25e6 / 625) / 2 / 100e3, 3e5 * ((25e6 / 625) / 2 / 100e3)))
    print("    which matches VIRT_HEIGHT_MIN/MAX = -+60000 km in the console")

    # ---- header packing -------------------------------------------------
    print()
    print("  header packing:")
    raw = pack_lfs_header("cyprus1", 35.0, 34.0, "yoshkar-ola", 56.38, 47.53,
                          1573127410, 10, 20000000, 250, 100000, 300,
                          0, 5000, 625, 25000000, False, 8192, 20000)
    fields = struct.unpack(LFS_STRUCT, raw)
    checks = [
        ("length", len(raw), 512),
        ("magic", fields[0], b"LFSG"),
        ("format_ver", round(fields[1], 3), 1.0),
        ("header_size", fields[3], 498),
        ("start_year", fields[10], 2019),
        ("start_daynumber", fields[11], 311),
        ("start_month", fields[12], 11),
        ("start_day", fields[13], 7),
        ("start_hour", fields[14], 11),
        ("start_minute", fields[15], 50),
        ("start_second", fields[16], 10),
    ]
    for name, got, want in checks:
        good = got == want
        ok = ok and good
        print("    %-16s %-12s %s" % (name, got, "ok" if good else "FAIL, want %s" % (want,)))

    print()
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


# ---------------------------------------------------------------- radio

# 25 MS/s of sc16 is 100 MB/s, four fifths of a gigabit link, and UHD's stock
# socket buffer is nowhere near enough to absorb a scheduling hiccup at that
# rate. A shortfall shows up as "D" on stderr -- packets the kernel dropped
# before UHD ever saw them, which is not the dechirp being slow. Raised here
# rather than left to the operator, since getting it wrong costs a sounding.
DEVICE_DEFAULTS = (("recv_buff_size", "100000000"),   # 100 MB, needs rmem_max
                   ("num_recv_frames", "4096"))


def with_device_defaults(args):
    """Add the socket settings the N210 needs, without overriding the caller."""
    have = set()
    for part in (args or "").split(","):
        if "=" in part:
            have.add(part.split("=", 1)[0].strip())
    extra = ["%s=%s" % (k, v) for k, v in DEVICE_DEFAULTS if k not in have]
    if not extra:
        return args
    return ",".join([a for a in [args] if a] + extra)


def open_radio(args, subdev, rate, freq, use_gpsdo=True):
    import uhd
    args = with_device_defaults(args)
    usrp = uhd.usrp.MultiUSRP(args)
    try:
        usrp.set_rx_subdev_spec(uhd.usrp.SubdevSpec(subdev))
    except Exception as exc:
        print("  could not set subdev %s: %s" % (subdev, exc))

    if use_gpsdo:
        for setter, source in (("set_clock_source", "gpsdo"),
                               ("set_time_source", "gpsdo")):
            try:
                getattr(usrp, setter)(source)
            except Exception as exc:
                print("  %s(gpsdo) failed: %s" % (setter, exc))

    usrp.set_rx_rate(rate, 0)
    usrp.set_rx_freq(uhd.types.TuneRequest(freq), 0)
    return usrp, uhd


class Logger:
    """Append to chirp.log beside the archive, and echo to the terminal.

    The original kept chirp.log and analyzed.log in the data directory. One
    file is enough, but the habit is worth keeping: an unattended sounder that
    leaves no trace of why it stopped is not much use.
    """

    def __init__(self, directory):
        self.path = os.path.join(directory, "chirp.log")
        try:
            os.makedirs(directory, exist_ok=True)
            self.fh = open(self.path, "a", encoding="utf-8")
        except OSError:
            self.fh = None

    def __call__(self, message):
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
        # flush: stdout is block-buffered when this runs under a service
        # manager or into a pipe, so without it everything since the last 4 kB
        # boundary is lost when the process is killed -- exactly the output you
        # need in order to find out why it was killed.
        print(message, flush=True)
        if self.fh:
            try:
                self.fh.write("%s %s\n" % (stamp, message))
                self.fh.flush()
            except OSError:
                pass


def status(*fields):
    """One machine-readable line for whatever launched us.

    The console runs the sounder as a child process and reads its stdout, so
    this is the whole progress channel: space-separated, prefixed STATUS, and
    flushed, because stdout is a pipe and therefore block-buffered. The console
    filters these out of the log pane and drives the session widget with them;
    anything else that reads the output can ignore them.
    """
    print("STATUS " + " ".join(str(f) for f in fields), flush=True)


class Radio:
    """The receiver, opened once and reused for every sounding.

    Opening a USRP and disciplining its clock from GPS takes several seconds.
    With rep=300 and dur=250 there are only fifty seconds between soundings, so
    doing that once rather than per capture is the difference between keeping
    the schedule and missing every other chirp.
    """

    def __init__(self, opts, cfg, first_cf):
        self.opts = opts
        self.sr = float(cfg["sample_rate"])
        self.dec = int(cfg["dec"])

        self.usrp, self.uhd = open_radio(opts.args, opts.subdev, self.sr,
                                         first_cf, use_gpsdo=not opts.no_gpsdo)
        self.sr = self.usrp.get_rx_rate()
        if getattr(opts, "gain", None) is not None:
            self.usrp.set_rx_gain(opts.gain, 0)
        if getattr(opts, "antenna", ""):
            self.usrp.set_rx_antenna(opts.antenna, 0)
        self.tuned = first_cf
        self.gps = None                  # unknown until discipline() runs
        self.clock_set = False
        self.authority = "host"

        stream_args = self.uhd.usrp.StreamArgs("fc32", "sc16")
        stream_args.channels = [0]
        self.streamer = self.usrp.get_rx_stream(stream_args)
        self.metadata = self.uhd.types.RXMetadata()

        # Block size rounded down to a multiple of the decimation: otherwise
        # every block leaves a remainder to carry and concatenate onto the next,
        # an eight-megabyte copy for nothing.
        self.spb = max(self.dec, (opts.spb // self.dec) * self.dec)
        self.nbuf = max(3, opts.buffers)
        self.pool = [np.empty((1, self.spb), dtype=np.complex64)
                     for _ in range(self.nbuf)]

    def reset_stream(self, log=None):
        """Throw the receive streamer away and build a new one.

        After a sustained overflow -- 135 of them, 27 s of samples lost, the
        receiver stalled 45 s of a 280 s capture -- this station's N210 stops
        answering: every following sounding returns
        rx_metadata_error_code.timeout with zero samples, and the run guard
        gives up after three. Draining between captures is not enough, because
        what is wedged is the stream itself rather than the socket.

        A new streamer is cheap next to re-opening the device, which would mean
        re-disciplining the clock from GPS and losing the schedule. Whether it
        clears this particular wedge is UNVERIFIED -- it could not be tested
        without provoking the fault on the radio -- so the guard is left in
        place behind it. If the timeouts survive a reset, the device really
        does want a power cycle and the guard still says so.
        """
        try:
            self.streamer.issue_stream_cmd(
                self.uhd.types.StreamCMD(self.uhd.types.StreamMode.stop_cont))
        except Exception:
            pass
        try:
            del self.streamer
        except Exception:
            pass
        stream_args = self.uhd.usrp.StreamArgs("fc32", "sc16")
        stream_args.channels = [0]
        self.streamer = self.usrp.get_rx_stream(stream_args)
        self.metadata = self.uhd.types.RXMetadata()
        if log:
            log("  receive stream rebuilt after a failed capture")

    def tune(self, cf):
        if cf != self.tuned:
            self.usrp.set_rx_freq(self.uhd.types.TuneRequest(cf), 0)
            self.tuned = cf

    def gps_locked(self, tries=3):
        """Is the GPSDO locked? Retried, because one read is not evidence.

        UHD logs "update_cache(): Malformed GPSDO string" against this FireFly,
        and a read that raises is indistinguishable here from a receiver that
        genuinely cannot see the sky. Demoting the clock to NTP on a single
        failed parse costs real delay accuracy -- a millisecond is 300 km -- so
        ask a few times before believing it.
        """
        last = None
        for attempt in range(max(1, tries)):
            try:
                value = getattr(self.usrp.get_mboard_sensor("gps_locked", 0),
                                "value", "")
                last = str(value).lower()
                if "true" in last:
                    return True
            except Exception as exc:
                last = "read failed: %s" % exc
            if attempt + 1 < tries:
                time.sleep(0.5)
        self.gps_detail = last
        return False

    def gps_why_unlocked(self):
        """A line explaining an unlocked GPSDO: satellites, or a failed read."""
        detail = getattr(self, "gps_detail", None)
        try:
            gga = str(getattr(self.usrp.get_mboard_sensor("gps_gpgga", 0),
                              "value", ""))
        except Exception:
            gga = ""
        # $GPGGA,time,lat,N,lon,E,quality,satellites,...
        parts = gga.split(",")
        if len(parts) > 7 and parts[6].strip().isdigit():
            quality, sats = parts[6].strip(), parts[7].strip()
            return ("fix quality %s, %s satellites in use"
                    % (quality, sats or "0"))
        if detail and "read failed" in detail:
            return ("the sensor could not be read (%s) -- note UHD's "
                    "\"Malformed GPSDO string\" warning" % detail)
        return "no NMEA available from the GPSDO"

    @staticmethod
    def host_synced():
        """Is this host's clock under NTP discipline? None if unknown."""
        import subprocess
        try:
            out = subprocess.run(
                ["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                capture_output=True, text=True, timeout=5)
            value = out.stdout.strip()
            return value == "yes" if value in ("yes", "no") else None
        except Exception:
            return None

    def discipline(self, log):
        """Put the radio's clock on a known epoch, and say which one.

        The radio must be set to *something*: a stream command is given as an
        absolute time in the radio's own base, so a clock nobody has set is a
        clock that makes every timed start either late or fifty years away.
        Leaving it unset when GPS was unlocked is what made a whole run of
        soundings fail with rx_metadata_error_code.late.

        GPS is preferred and is real UTC. Failing that the system clock is used,
        which is only as good as NTP but is at least an epoch we share.
        """
        uhd = self.uhd
        locked = self.gps_locked()
        if locked != self.gps:
            log("  GPS %s" % ("locked" if locked else "LOST LOCK"))
            if not locked:
                log("  %s" % self.gps_why_unlocked())
        self.gps = locked

        try:
            if locked:
                gps_time = int(float(getattr(
                    self.usrp.get_mboard_sensor("gps_time", 0), "value")))
                self.usrp.set_time_next_pps(uhd.types.TimeSpec(gps_time + 1))
                time.sleep(1.2)
                source = "GPS"
            else:
                # No PPS worth waiting for; set it directly and accept the
                # tens of milliseconds that costs.
                self.usrp.set_time_now(uhd.types.TimeSpec(time.time()))
                source = "the system clock"
            now = self.usrp.get_time_now().get_real_secs()
            log("  radio clock set from %s: %s UTC (%+.3f s from this host)"
                % (source, time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(now)),
                   now - time.time()))
            self.clock_set = True
        except Exception as exc:
            log("  *** could not set the radio clock: %s" % exc)
            self.clock_set = False

        # Decide once which clock to schedule against, and check the answer
        # rather than assuming it.
        #
        # "GPS is locked, therefore the radio holds UTC" is not safe on this
        # hardware. With the host under NTP at about a millisecond, the radio's
        # clock still read 3.9 s away right after being set from GPS -- the
        # gps_time sensor returns stale values, times out, and sometimes throws.
        # A disciplined host beats a GPS reading nobody checked.
        # Precision matters more than it looks. A start-time error of dt puts
        # the whole echo at an apparent delay dt out, and the delay axis is
        # light travel time: one millisecond is 300 km against a window 1680 km
        # wide. GPS is good to microseconds, NTP over a LAN to about a
        # millisecond -- so when both are available and they agree, the radio's
        # clock is the better one to schedule against. NTP's job here is to
        # corroborate it, not to replace it.
        synced = self.host_synced()
        offset = self.offset()
        self.authority = "host"
        if synced:
            if offset is not None and abs(offset) > 0.1:
                log("  *** the radio's clock is %+.3f s from an NTP-synchronised"
                    % offset)
                log("  *** host. Whatever GPS reported, that is not UTC --")
                log("  *** scheduling against this host instead.")
            elif locked and self.clock_set:
                self.authority = "radio"
                log("  clocks agree to %.0f ms; scheduling against the radio,"
                    % (abs(offset or 0.0) * 1e3))
                log("  whose GPS clock is the more precise of the two")
            else:
                log("  scheduling against this host (NTP)")
        elif locked and self.clock_set:
            self.authority = "radio"
            log("  host clock is not NTP-disciplined; scheduling against the")
            log("  radio's GPS clock, which is the better of the two")
        else:
            log("  *** neither clock is disciplined: no NTP here and no GPS")
            log("  *** lock there. Timing is whatever this host believes.")

        if not locked:
            log("  *** Without GPS the delay axis is only as good as this")
            log("  *** host's clock. A millisecond is about 300 km of range.")

    def offset(self, log=None):
        """radio time minus system time, or None if unreadable."""
        try:
            radio_time = self.usrp.get_time_now().get_real_secs()
            measured_at = time.time()
        except Exception:
            return None
        offset = radio_time - measured_at
        path = getattr(self.opts, "gpsdo_offset_file", "")
        if (log is not None and path and self.authority == "radio"
                and math.isfinite(offset) and self.gps_locked(tries=1)):
            try:
                write_gpsdo_offset(path, offset, measured_at)
            except OSError as exc:
                log("  *** could not publish the GPSDO offset to %s (%s)" % (path, exc))
            else:
                log("  time     GPSDO is %+.6f s from this host" % offset)
        return offset


def write_gpsdo_offset(path, offset, measured_at):
    """Publish one complete clock measurement with a same-directory rename."""
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=os.path.dirname(os.path.abspath(path)),
                                         encoding="utf-8", delete=False) as fh:
            temp = fh.name
            json.dump({"offset": offset, "measured_at": measured_at}, fh, allow_nan=False)
        os.replace(temp, path)
        temp = None
    finally:
        if temp is not None:
            os.unlink(temp)


class SoapyTimingError(RuntimeError):
    """A device cannot establish or preserve the sample timeline."""


class HTimeTrigger:
    """Arm the next hardware PPS and date contiguous samples from its trigger."""

    DISABLED = 0xffffffff
    TICK_NS = 5
    SETTINGS = {"clkout_enable", "hw_sync_mode", "htime.clk_freq",
                "htime.mcu_clk_sync", "htime.divisor_next_pps",
                "htime.seconds_next_pps", "htime.trig_delay_next_pps",
                "htime.seconds_now", "htime.ticks_now"}

    def __init__(self, device, label, host_ns, target_ns, stop):
        self.device = device
        self.label = label
        self.host_ns = host_ns
        self.sent = 0
        self.verified = False
        before = host_ns()
        clock = device.getHardwareTime()
        after = host_ns()
        if abs(clock - (before + after) // 2) > 100_000_000:
            before = host_ns()
            clock = device.getHardwareTime()
            after = host_ns()
        delta = clock - (before + after) // 2
        if abs(delta) > 100_000_000:
            raise SoapyTimingError("%s could not align the HTime clock to the host" % label)
        second, delay = divmod(target_ns + delta - round(START_LEAD * NS_PER_SECOND), NS_PER_SECOND)
        ticks = max(200_000, delay // self.TICK_NS)
        boundary = second * NS_PER_SECOND
        self.hardware_epoch = boundary + ticks * self.TICK_NS
        self.epoch = self.hardware_epoch - delta
        self.disable()
        if device.getHardwareTime() >= boundary - NS_PER_SECOND:
            raise SoapyTimingError("%s has insufficient lead to clear and arm the HTime trigger" % label)
        while not stop["now"]:
            now = device.getHardwareTime()
            if now >= boundary - 800_000_000:
                break
            if host_ns() >= self.epoch:
                raise SoapyTimingError("%s HTime clock did not advance to its arming window" % label)
            time.sleep(0.05)
        if stop["now"]:
            return
        if now >= boundary - 100_000_000:
            raise SoapyTimingError("%s missed the HTime trigger arming window" % label)
        device.writeSetting("hw_sync_mode", "true")
        device.writeSetting("htime.seconds_next_pps", str(second))
        device.writeSetting("htime.trig_delay_next_pps", str(ticks))
        if device.getHardwareTime() >= boundary - 50_000_000:
            raise SoapyTimingError("%s missed the HTime trigger arming window" % label)

    def disable(self):
        """Clear the trigger compare at the next hardware PPS."""
        self.device.writeSetting("htime.trig_delay_next_pps", str(self.DISABLED))

    def timestamp(self, count, sr, log):
        """Verify the armed clock once and advance by the exact sample count."""
        if not self.verified:
            before = self.host_ns()
            try:
                seconds = int(self.device.readSetting("htime.seconds_now"))
                ticks = int(self.device.readSetting("htime.ticks_now"))
                after = self.host_ns()
                if after // NS_PER_SECOND != before // NS_PER_SECOND:
                    seconds = int(self.device.readSetting("htime.seconds_now"))
                    ticks = int(self.device.readSetting("htime.ticks_now"))
                    before, after = after, self.host_ns()
            except (TypeError, ValueError) as exc:
                raise SoapyTimingError("%s could not read the armed HTime clock" % self.label) from exc
            clock = seconds * NS_PER_SECOND + ticks * self.TICK_NS
            residual = clock - (before + after) // 2
            if clock < self.hardware_epoch or not 0 <= ticks < NS_PER_SECOND // self.TICK_NS or abs(residual) > 100_000_000:
                raise SoapyTimingError("%s did not confirm the armed HTime trigger" % self.label)
            log("  time     %s HTime clock is %+.6f s from the corrected host after the trigger"
                % (self.label, residual / NS_PER_SECOND))
            self.disable()
            self.verified = True
        timestamp = self.epoch + round(self.sent * NS_PER_SECOND / sr)
        self.sent += count
        return timestamp


class SoapyRadio:
    """Feed the live capture pipeline complex samples dated by the device."""

    def __init__(self, opts, cfg, first_cf):
        try:
            import SoapySDR
        except ImportError as exc:
            raise RuntimeError("%s needs the SoapySDR Python bindings" % opts.soapy) from exc
        self.api = SoapySDR
        self.opts = opts
        self.label = opts.soapy
        self.device = SoapySDR.Device(self.label)
        if not self.device.hasHardwareTime():
            raise self.missing_timestamps()
        htime = HTimeTrigger.SETTINGS <= {entry.key for entry in self.device.getSettingInfo()}
        if "driver=hackrf-htime" in self.label.split(",") and not htime:
            raise SoapyTimingError("%s does not expose the required HTime trigger settings" % self.label)
        self.htime = htime
        self.htime_aligned = False
        self.rx = SoapySDR.SOAPY_SDR_RX
        self.device.setSampleRate(self.rx, 0, cfg["sample_rate"])
        self.sr = self.device.getSampleRate(self.rx, 0)
        if self.htime and self.sr != HTIME_RATE:
            raise ValueError("%s requires a 10 MS/s sample rate for HTime" % self.label)
        self.tuned = None
        self.tune(first_cf)
        if opts.gain is not None:
            self.device.setGain(self.rx, 0, opts.gain)
        if opts.antenna:
            self.device.setAntenna(self.rx, 0, opts.antenna)
        self.dec = int(cfg["dec"])
        self.spb = max(self.dec, opts.spb // self.dec * self.dec)
        self.nbuf = max(3, opts.buffers)
        self.pool = [np.empty((1, self.spb), dtype=np.complex64) for _ in range(self.nbuf)]
        self.offset = 0.0
        self.warned_offset = False
        self.start_lead = 3.0 if self.htime else START_LEAD

    def missing_timestamps(self):
        """Name the device that cannot date samples."""
        hint = ", so use driver=hackrf-htime with the HTime firmware" if "driver=hackrf" in self.label.split(",") else ""
        return SoapyTimingError("%s has no receive timestamps%s" % (self.label, hint))

    def tune(self, cf):
        if cf != self.tuned:
            self.device.setFrequency(self.rx, 0, cf)
            self.tuned = cf

    def refresh_offset(self, log):
        """Use only current, finite GPSDO measurements from this host."""
        path = self.opts.gpsdo_offset_file
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            offset = float(data["offset"])
            age = self.host_ns(use_offset=False) / NS_PER_SECOND - float(data["measured_at"])
            if math.isfinite(offset * NS_PER_SECOND) and 0 <= age <= GPSDO_OFFSET_MAX_AGE:
                self.offset = offset
                self.warned_offset = False
                return
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            pass
        self.offset = 0.0
        if not self.warned_offset:
            log("  *** GPSDO offset is unavailable or stale, so scheduling uses the host NTP clock")
            self.warned_offset = True

    def host_ns(self, use_offset=True):
        """Return the current host clock in the selected time base."""
        now = time.time_ns()
        return now + round(self.offset * NS_PER_SECOND) if use_offset else now

    def start(self, target_ns, log, stop):
        """Arm a receive clock before activating the stream."""
        self.trigger = None
        self.clock_aligned = False
        self.stream = self.device.setupStream(self.rx, self.api.SOAPY_SDR_CF32, [0])
        if self.htime:
            if not self.htime_aligned:
                self.device.writeSetting("clkout_enable", "true")
                self.device.writeSetting("htime.mcu_clk_sync", "true")
                self.device.writeSetting("htime.clk_freq", str(HTIME_RATE))
                self.device.writeSetting("htime.divisor_next_pps", str(NS_PER_SECOND // HTimeTrigger.TICK_NS - 1))
                self.device.setHardwareTime(self.host_ns())
                self.htime_aligned = True
            self.trigger = HTimeTrigger(self.device, self.label, self.host_ns, target_ns, stop)
            if stop["now"]:
                return
            self.read_size = self.device.getStreamMTU(self.stream)
            if not 0 < self.read_size <= self.spb:
                raise ValueError("%s needs at least %d samples per receive buffer"
                                 % (self.label, self.read_size))
            result = self.device.activateStream(self.stream)
            if self.device.getHardwareTime() >= self.trigger.hardware_epoch:
                raise SoapyTimingError("%s activated after its HTime trigger" % self.label)
        else:
            self.read_size = self.spb
            result = self.device.activateStream(self.stream)
        if result != 0:
            raise RuntimeError("%s could not activate RX (%s)" % (self.label, self.api.errToStr(result)))
        self.log = log

    @contextmanager
    def receiving(self, target_ns, log, stop):
        """Release the stream and clear the trigger after every capture attempt."""
        self.stream = None
        try:
            self.start(target_ns, log, stop)
            yield
        finally:
            try:
                if self.stream is not None:
                    try:
                        self.device.deactivateStream(self.stream)
                    finally:
                        self.device.closeStream(self.stream)
            finally:
                if self.htime:
                    self.device.writeSetting("htime.trig_delay_next_pps", str(HTimeTrigger.DISABLED))

    def recv(self, buf, timeout):
        """Return samples and expose their first timestamp in integer nanoseconds."""
        result = self.device.readStream(self.stream, [buf[0]], self.read_size,
                                        timeoutUs=int(timeout * 1e6))
        self.error_code = "none"
        if result.ret <= 0:
            if result.ret in (0, self.api.SOAPY_SDR_TIMEOUT):
                self.error_code = "timeout"
            elif result.ret == self.api.SOAPY_SDR_OVERFLOW:
                if self.trigger:
                    raise RuntimeError("%s lost samples after its HTime trigger" % self.label)
                self.error_code = "overflow"
            else:
                self.error_code = "%s receive failed (%s)" % (self.label, self.api.errToStr(result.ret))
            return 0
        trigger_time = self.trigger.timestamp(result.ret, self.sr, self.log) if self.trigger else None
        if result.flags & self.api.SOAPY_SDR_HAS_TIME:
            if self.trigger is None and not self.clock_aligned:
                self.device.setHardwareTime(self.host_ns())
                self.clock_aligned = True
                return 0
            if result.timeNs <= 0:
                raise self.missing_timestamps()
            self.time_ns = result.timeNs
        elif trigger_time is not None:
            self.time_ns = trigger_time
        else:
            raise self.missing_timestamps()
        return result.ret


def capture_one(radio, opts, cfg, sounder, t0, t1, dur, path, log, stop):
    """Record and dechirp one sounding. Returns a dict describing what happened."""

    soapy = isinstance(radio, SoapyRadio)
    uhd = None if soapy else radio.uhd
    sr, dec, spb = radio.sr, radio.dec, radio.spb
    cf = float(sounder["cf"])
    rate = float(sounder["rate"])
    f0 = -sr / 2.0

    result = {"path": path, "sounder": sounder["name"], "t0": t0,
              "overflows": 0, "got": 0, "written": 0, "short_reads": 0,
              "busy": 0.0, "stalled": 0.0, "elapsed": 0.0, "wanted": int(sr * dur),
              "incomplete": True, "error": None, "aborted": False,
              # report() gets sr and dec but not the sweep rate, and it needs
              # it to say how much of the band a gap cost.
              "rate": rate}

    radio.tune(cf)

    header = lfs_header(cfg, sounder, t0, sr, dec, cfg.get("whiten", False), dur)

    # Stream commands name a time in the radio's own base, so the target has to
    # be expressed in that base -- and which clock is authoritative decides how.
    #
    # GPS-locked, the radio holds real UTC and t1 is already in its base. That
    # is the configuration that produced a correct ionogram, with the host's
    # clock reading 3.9 s different at the time: correcting for that offset
    # would have started the sweep 3.9 s late, which at 100 kHz/s is 390 kHz of
    # beat offset and no trace at all.
    #
    # Without GPS there is nothing better than this host, so the offset is
    # measured and applied. That also covers a radio still counting from boot.
    if soapy:
        offset = radio.offset
    elif getattr(opts, "gpsdo_offset_file", ""):
        offset = radio.offset(log)
    else:
        offset = radio.offset()
    if offset is None:
        log("  *** cannot read the radio's clock; assuming it matches ours")
        offset = 0.0
    target = t1 if soapy or radio.authority == "radio" else t1 + offset

    # Wait in short steps -- so a stop signal is acted on within half a second
    # rather than whenever the radio next returns -- and measure the remaining
    # time in the radio's base, not this host's. Waiting until "t1 minus five
    # seconds" by a host clock 3.9 s adrift leaves only 1.1 s of real lead,
    # which is how a correctly scheduled capture still managed to miss its own
    # start.
    LEAD = 5.0
    while target - (time.time() + offset) > LEAD:
        if stop["now"]:
            result["aborted"] = True
            return result
        time.sleep(0.5)

    if soapy:
        radio.refresh_offset(log)
        offset = radio.offset
    radio_now = time.time() + offset
    start_lead = radio.start_lead if soapy else START_LEAD
    lead = target - radio_now
    skip = 0 if lead >= start_lead else int(math.ceil((start_lead - lead) * sr / dec)) * dec
    if skip >= result["wanted"]:
        raise ValueError("the sounding ended %.1f s before the radio could start" % (skip / sr - dur))
    target += skip / sr
    lead += skip / sr
    result["late"] = skip / sr
    if skip:
        log("  joining late: the first %.3f s of the sweep (%.1f kHz) are left blank"
            % (skip / sr, skip / sr * rate / 1e3))

    if not soapy and abs(offset) > 1.0:
        log("  radio clock is %+.3f s from this host; scheduling against %s"
            % (offset, "the radio (GPS)" if radio.authority == "radio"
               else "this host"))

    if not soapy:
        cmd = uhd.types.StreamCMD(uhd.types.StreamMode.start_cont)
        timed = False
        if lead < START_LEAD:
            log("  *** %.2f s until the start in the radio's clock -- too late to"
                % lead)
            log("  *** schedule. Starting now; the sweep will not be aligned.")
        else:
            try:
                cmd.stream_now = False
                cmd.time_spec = uhd.types.TimeSpec(float(target))
                radio.streamer.issue_stream_cmd(cmd)
                timed = True
            except Exception as exc:
                log("  timed start refused (%s)" % exc)
        if not timed:
            cmd.stream_now = True
            radio.streamer.issue_stream_cmd(cmd)
    result["lead"] = lead

    dech = Dechirper(sr, f0, rate, dec, skip)
    whit = make_whitener(cfg, opts)
    free_q = queue.Queue()
    full_q = queue.Queue()
    for b in radio.pool:
        free_q.put(b)
    buf = free_q.get()
    failure = []
    counters = {"written": skip // dec, "busy": 0.0, "busy_whiten": 0.0}

    # Whitening gets its own thread rather than sharing the dechirp's.
    #
    # Sharing one makes the two costs add, and on the sounding laptop that is
    # the difference between working and not: 56 MS/s for the dechirp alone and
    # 38 for the whitening, which share out to 23 MS/s together -- under the 25
    # needed -- but pipeline to min(38, 56) = 38. The stages are independent, so
    # there is no reason to pay the sum.
    #
    # The queue is bounded. Unbounded, a dechirp that fell behind would grow it
    # until the machine swapped, which is a worse failure than dropping the
    # capture.
    dech_q = queue.Queue(maxsize=8) if whit is not None else None

    def whiten_worker():
        while True:
            item = full_q.get()
            if item is None:
                dech_q.put(None)
                return
            block, count, recycle = item
            try:
                started = time.perf_counter()
                # Safe to hand the pool buffer straight back afterwards:
                # feed() copies its carry and the transform allocates.
                out = whit.feed(block[0, :count])
                counters["busy_whiten"] += time.perf_counter() - started
            except Exception as exc:            # keep the receive loop alive
                failure.append(exc)
                out = None
            finally:
                # Only real pool buffers go back. A gap filler is a throwaway
                # array of its own size; returning it would hand the receive
                # loop a buffer too small for the next recv.
                if recycle:
                    free_q.put(block)
            if out is not None and len(out):
                dech_q.put(out)

    def dechirp_worker(fh):
        """Second half of the pipeline, or the whole of it when not whitening."""
        while True:
            if dech_q is not None:
                samples = dech_q.get()
                if samples is None:
                    return
                block = None
            else:
                item = full_q.get()
                if item is None:
                    return
                block, count, recycle = item
                samples = block[0, :count]
                if not recycle:
                    block = None            # a gap filler, not a pool buffer
            try:
                started = time.perf_counter()
                out = dech.feed(samples)
                if len(out):
                    out.tofile(fh)
                    counters["written"] += len(out)
                counters["busy"] += time.perf_counter() - started
            except Exception as exc:
                failure.append(exc)
            finally:
                if block is not None:
                    free_q.put(block)

    wanted = result["wanted"]
    got_total = skip
    fed = skip                    # samples handed to the pipeline, gaps included
    gap_total = 0
    gap_marks = []                # (seconds into the sweep, seconds lost)
    drift_total = 0               # sub-threshold timestamp jitter, not filled
    GAP_DEAD_BAND = 1024          # samples; see the comment at the fill site
    t_zero = None
    fill_gaps = not opts.no_gap_fill
    MAX_GAP_FILL = int(sr)        # one second; beyond that the capture is lost
    overflows = 0
    short_reads = 0
    stalled = 0.0
    waited = 0.0
    began = None
    last_tick = 0.0
    timing_error = None
    target_ns = int(t1) * NS_PER_SECOND + round((t1 % 1) * NS_PER_SECOND + skip * NS_PER_SECOND / sr)
    stream = radio.receiving(target_ns, log, stop) if soapy else nullcontext()

    with stream, open(path, "wb") as fh:
        # Before anything else, and flushed: the worker writes through
        # ndarray.tofile, which goes at the file descriptor rather than through
        # this object's buffer. Leaving 512 bytes in the buffer while another
        # thread writes past it is exactly the corruption this prevents.
        fh.write(header)
        fh.write(np.zeros(skip // dec, dtype=np.complex64).tobytes())
        fh.flush()

        thread = None
        whiten_thread = None
        if opts.threads:
            thread = threading.Thread(target=dechirp_worker, args=(fh,),
                                      daemon=True)
            thread.start()
            if whit is not None:
                whiten_thread = threading.Thread(target=whiten_worker,
                                                 daemon=True)
                whiten_thread.start()

        while got_total < wanted:
            if stop["now"]:
                result["aborted"] = True
                break
            timeout = 10.0 if began is None else 2.0
            if soapy:
                try:
                    got = radio.recv(buf, timeout)
                except SoapyTimingError as exc:
                    timing_error = exc
                    break
                except RuntimeError as exc:
                    result["error"] = str(exc)
                    break
                error_code = radio.error_code
            else:
                got = radio.streamer.recv(buf, radio.metadata, timeout)
                error_code = str(radio.metadata.error_code)
            code = error_code.lower()
            if "overflow" in code:
                overflows += 1
            elif "timeout" in code and began is None:
                # Nothing has arrived yet, which before the scheduled start is
                # the expected state rather than a fault. Treating it as fatal
                # made a capture give up on its own start. Keep waiting until
                # the start is comfortably past.
                waited += timeout
                if time.time() + offset > target + 15.0:
                    result["error"] = "no samples by %.0f s after the scheduled start" % 15.0
                    break
                continue
            elif "none" not in code and got == 0:
                result["error"] = error_code
                break
            if got <= 0:
                if soapy and time.time() + offset > target + dur + 15.0:
                    result["error"] = "%s did not complete its receive window" % radio.label
                    break
                continue
            gap = 0
            if soapy:
                expected = skip + round((radio.time_ns - target_ns) * sr / NS_PER_SECOND)
                gap = expected - fed
                if gap < 0:
                    trim = min(got, -gap)
                    got -= trim
                    if not got:
                        if time.time() + offset > target + 15.0:
                            result["error"] = "%s receive timestamps did not reach the scheduled capture" % radio.label
                            break
                        continue
                    buf[0, :got] = buf[0, trim:trim + got]
                    gap = 0
                if began is not None and not fill_gaps:
                    gap = 0
                if gap > MAX_GAP_FILL or gap >= wanted - fed:
                    result["error"] = "%s receive timestamps skipped the remaining capture window or more than one second" % radio.label
                    break
            if began is None:
                began = time.time()
            if got != spb:
                short_reads += 1

            # Close any gap the radio left, before the samples that follow it.
            #
            # An overflow does not merely lose signal: the samples after it
            # arrive with no marker, so the dechirp mixes them against a
            # replica for the wrong instant. The replica sweeps at `rate`, so
            # losing `d` seconds of samples moves every subsequent echo by
            # exactly `d` in apparent delay -- 1 ms of loss is 300 km, and the
            # delay window is only a few ms wide. One overflow of a few
            # milliseconds therefore pushes the trace out of the window for the
            # whole remainder of the sounding, which looks like an ionogram
            # sharply cut at the frequency the sweep had reached.
            #
            # UHD timestamps every buffer, so the true index is knowable.
            # Padding the gap with zeros rather than re-basing the phase keeps
            # the whitener, the decimator and the file length all aligned; the
            # lost stretch goes blank instead of taking the rest with it.
            if not soapy and fill_gaps and md_secs(radio.metadata) is not None:
                ts = md_secs(radio.metadata)
                if t_zero is None:
                    t_zero = ts
                expected = int(round((ts - t_zero) * sr))
                gap = expected - fed
                # Below the dead-band it is arithmetic, not loss. UHD hands
                # back the timestamp as a double, and at Unix-epoch magnitude
                # one ulp is already 6 samples at 25 MS/s -- so expected-fed
                # rattles by a few samples on every buffer. Filling those
                # inserted 5838 zeros across a clean 245 s capture, in 1959
                # separate "gaps" of 2.98 samples, which is exactly the shape
                # of rounding noise and nothing like an overflow. It was not
                # harmless either: the insertions accumulate, so the trace
                # drifted 70 km -- about ten delay bins -- by the end of the
                # sweep.
                #
                # 1024 samples is 172x the timestamp's own precision and still
                # under two delay bins, so nothing that matters is suppressed
                # and nothing that does not is inserted.
                if 0 < gap < GAP_DEAD_BAND:
                    drift_total += gap
                    gap = 0
                if gap < 0:
                    # Time ran backwards: a retune or a stream restart. Re-base
                    # rather than trying to remove samples already written.
                    t_zero = ts - fed / sr

            if gap > 0:
                gap = min(gap, wanted - fed, MAX_GAP_FILL)
                gap_total += gap
                # Where in the sweep, so a pattern is visible. Losses
                # bunched at the start mean something else on the machine
                # is busy then -- the console rendering the capture that
                # just landed, say -- while losses spread evenly mean the
                # link simply cannot hold the rate.
                gap_marks.append((fed / sr, gap / sr))
                while gap > 0:
                    chunk = min(gap, spb)
                    zeros = np.zeros((1, chunk), dtype=np.complex64)
                    if thread is not None:
                        full_q.put((zeros, chunk, False))
                    else:
                        samples = zeros[0, :chunk]
                        if whit is not None:
                            samples = whit.feed(samples)
                        out = dech.feed(samples) if len(samples) else samples
                        if len(out):
                            out.tofile(fh)
                            counters["written"] += len(out)
                    fed += chunk
                    got_total += chunk
                    gap -= chunk

            take = min(got, wanted - got_total)
            got_total += take
            fed += take

            # A tick a second is enough for a progress bar and cheap enough
            # not to matter inside the receive loop.
            now = time.time()
            if now - last_tick >= 1.0:
                last_tick = now
                status(sounder["name"], "capturing",
                       "%.4f" % (got_total / float(wanted)),
                       overflows)

            if thread is not None:
                full_q.put((buf, take, True))
                waited = time.perf_counter()
                buf = free_q.get()          # blocks if the dechirp fell behind
                stalled += time.perf_counter() - waited
            else:
                started = time.perf_counter()
                samples = buf[0, :take]
                if whit is not None:
                    samples = whit.feed(samples)
                out = dech.feed(samples) if len(samples) else samples
                if len(out):
                    out.tofile(fh)
                    counters["written"] += len(out)
                counters["busy"] += time.perf_counter() - started

        if thread is not None:
            # In order: the sentinel travels down the pipeline, so the dechirp
            # stage cannot finish before the whitening stage has forwarded it.
            full_q.put(None)
            if whiten_thread is not None:
                whiten_thread.join()
            thread.join()

    # Drain before returning. Stopping tells the radio to stop sending; it does
    # not empty what is already in flight or sitting in the socket. Leave that
    # there and the next capture's first recv meets stale packets out of
    # sequence and never recovers -- which is exactly the shape of the failure
    # here: one good sounding, then every one after it timing out with no
    # samples at all.
    drained = 0
    if not soapy:
        radio.streamer.issue_stream_cmd(
            uhd.types.StreamCMD(uhd.types.StreamMode.stop_cont))
        deadline = time.time() + 3.0
        while time.time() < deadline:
            try:
                got = radio.streamer.recv(buf, radio.metadata, 0.1)
            except Exception:
                break
            if got == 0:
                break
            drained += got
    if drained:
        result["drained"] = drained

    if failure:
        result["error"] = "dechirp thread: %s" % failure[0]

    result["got"] = got_total
    result["written"] = counters["written"]
    # Whichever stage is busier is the one that decides whether the sounder
    # keeps up; reporting only the dechirp would hide a whitener at 100%.
    result["busy"] = max(counters["busy"], counters["busy_whiten"])
    result["busy_whiten"] = counters["busy_whiten"]
    result["overflows"] = overflows
    result["gap_samples"] = gap_total
    result["gap_marks"] = gap_marks
    result["drift_samples"] = drift_total
    result["short_reads"] = short_reads
    result["stalled"] = stalled
    result["elapsed"] = (time.time() - began) if began else 0.0
    result["incomplete"] = got_total < wanted

    # A capture that stopped early is not a capture. Rename it so the console
    # does not try to load a header promising 250 s in front of no data.
    if result["incomplete"]:
        partial = path + ".partial"
        try:
            os.replace(path, partial)
            result["path"] = partial
        except OSError:
            pass

    try:
        result["bytes"] = os.path.getsize(result["path"])
    except OSError:
        result["bytes"] = 0
    if timing_error is not None:
        raise timing_error
    return result


_ADVISED = {}


def report(result, opts, sr, dec, log):
    """Say what one capture did. Returns 0 clean, 1 lossy, 2 failed."""
    log("  received  %d samples (%.1f s of signal)"
        % (result["got"], result["got"] / sr))
    if result["short_reads"]:
        log("  short reads %d (recv returned less than a full block)"
            % result["short_reads"])

    # Stat the file rather than reporting what we believe we wrote. Reporting
    # the computed size once hid a missing header through several captures: the
    # number printed was right every time and the file was wrong every time.
    expected = LFS_TOTAL + result["written"] * 8
    log("  wrote     %d samples at %.0f Hz -> %d bytes"
        % (result["written"], sr / dec, result["bytes"]))
    if result["bytes"] != expected:
        log("  *** expected %d bytes (%d header + %d samples); the file is %+d off"
            % (expected, LFS_TOTAL, result["written"] * 8,
               result["bytes"] - expected))
    log("  overflows %d" % result["overflows"])
    drift = result.get("drift_samples", 0)
    if drift > 0 and result["elapsed"] > 1.0:
        # Worth showing, since a rise here would mean the radio's clock and
        # this host's arithmetic really are diverging rather than merely
        # rounding. Not filled: see GAP_DEAD_BAND.
        log("  timestamp jitter %d samples (%.3f ms) below the fill threshold"
            % (drift, 1000.0 * drift / sr))
    if result.get("gap_samples", 0) > 0:
        lost_ms = 1000.0 * result["gap_samples"] / sr
        cause = "in timestamp gaps" if getattr(opts, "soapy", "") else "to overflow"
        log("  lost %d samples (%.1f ms) %s, zero-filled"
            % (result["gap_samples"], lost_ms, cause))
        marks = result.get("gap_marks") or []
        if len(marks) > 1:
            first, last = marks[0][0], marks[-1][0]
            span = result["elapsed"] if result["elapsed"] > 1.0 else 1.0
            log("  %d gaps between %.0f s and %.0f s of the %.0f s sweep"
                % (len(marks), first, last, span))
            if last < 0.4 * span:
                log("  *** all of them in the first %.0f%% of the capture, so"
                    % (100.0 * last / span))
                log("  *** something else on this machine is busy just after a")
                log("  *** sounding lands -- the console rendering it, most")
                log("  *** likely. A steady rate of loss would look different.")
        sweep_rate = float(result.get("rate", 0.0))
        if sweep_rate > 0.0:
            log("  that stretch of the sweep is blank -- %.1f kHz of band, "
                "against %.0f kHz/s swept"
                % (lost_ms * sweep_rate / 1e6, sweep_rate / 1e3))

    # Not "how many times real time": the radio delivers samples at exactly sr,
    # so a live capture can never finish faster than the signal arrives and that
    # ratio is pinned at 1.0 however much headroom there is. What matters is how
    # much of the wall clock the dechirp needed.
    if result["elapsed"] > 1.0 and not result["incomplete"]:
        occupancy = result["busy"] / result["elapsed"]
        log("  dechirp   busy %.0f%% of the capture (%.1f s of %.1f s)"
            % (100 * occupancy, result["busy"], result["elapsed"]))
        if result.get("busy_whiten", 0.0) > 0.0:
            log("  whitening busy %.0f%% of the capture (%.1f s, own thread)"
                % (100 * result["busy_whiten"] / result["elapsed"],
                   result["busy_whiten"]))
        if opts.threads:
            log("  receiver  stalled %.2f s waiting for a free buffer"
                % result["stalled"])
        headroom = (1.0 / occupancy) if occupancy > 0 else float("inf")
        if occupancy < 0.7:
            log("  %.1fx headroom -- comfortable." % headroom)
        elif occupancy < 0.95:
            log("  %.1fx headroom -- it fits, but anything else running will"
                " cost samples." % headroom)
        else:
            log("  *** no headroom. The dechirp is saturating a core; expect")
            log("  *** overflows whenever the machine does anything else.")

    if result["aborted"]:
        log("  stopped on request after %.1f s" % (result["got"] / sr))
        return 2
    if result["incomplete"]:
        log("  *** CAPTURE FAILED after %.1f s of the %.0f s expected"
            % (result["got"] / sr, result["wanted"] / sr))
        if result["error"]:
            log("  *** %s" % result["error"])
        log("  *** kept as %s" % os.path.basename(result["path"]))
        if opts.args and "frame_size" in opts.args:
            log("  *** You passed a frame size in --args. A stream that dies")
            log("  *** immediately is the signature of a path that cannot carry")
            log("  *** the frames it agreed to. Retry without it.")
        return 2

    if result["overflows"] == 0:
        log("  clean capture")
        return 0

    # Overflows here are not the dechirp being too slow on average -- occupancy
    # says otherwise -- but it falling behind in bursts, and the receiver having
    # nowhere to put samples while it catches up. The stall time is the
    # giveaway: it tracks the overflow count almost exactly.
    bursty = result["stalled"] > 1.0

    # How much was actually lost, now that it is measured rather than assumed.
    # This used to say "gaps of well under a millisecond each" on faith. A real
    # capture reported two overflows totalling 143.4 ms -- some seventy
    # milliseconds each, not a fraction of one -- so the verdict is taken from
    # the gap, not the count.
    lost_ms = 1000.0 * result.get("gap_samples", 0) / sr
    if result["overflows"] <= 5 and not bursty and lost_ms < 1.0:
        log("  %d overflow%s, %.2f ms lost in total -- a chirp sounding"
            % (result["overflows"], "" if result["overflows"] == 1 else "s",
               lost_ms))
        log("  integrates across the whole sweep, so this costs a little SNR"
            " rather than the trace")
        return 0

    log("  *** %d overflows, %.1f ms of samples lost, %.1f s with no free buffer"
        % (result["overflows"], lost_ms, result["stalled"]))
    if lost_ms >= 1.0:
        log("  *** zero-filled, so the sweep stays aligned and only that")
        log("  *** stretch is blank. Without the fill each lost millisecond")
        log("  *** would move every later echo 300 km and cut the ionogram")
        log("  *** dead at the frequency the sweep had reached.")

    # The explanation is the same every time and this log runs for days. Say it
    # once per run and let the one-line summary above stand thereafter.
    if bursty and not _ADVISED.get("bursty"):
        _ADVISED["bursty"] = True
        log("  *** (the dechirp used only %.0f%% of the clock, so it is not too"
            % (100 * result["busy"] / max(result["elapsed"], 1e-9)))
        log("  *** slow -- it stalls in bursts. --buffers 32 rides those out,")
        log("  *** and anything else heavy on this machine competes for the")
        log("  *** same four cores. Said once; the line above says the rest.)")
    return 1


def pick_next(windows, now=None, after_slots=None, lead=-LATE_JOIN):
    """Return the sounder, scheduled slot, capture start and length.

    A capture start up to -lead seconds past still counts, to be joined late,
    while a slot named in after_slots is never offered again.
    """
    if now is None:
        now = time.time()
    best = None
    for s, offset, duration in windows:
        t0 = determine_next(s["rep"], s["chirpt"], now - offset, lead)
        if after_slots and s["name"] in after_slots:
            t0 = max(t0, determine_next(s["rep"], s["chirpt"], after_slots[s["name"]]))
        t1 = t0 + offset
        if best is None or t1 < best[2]:
            best = s, t0, t1, duration
    return best


def countdown(t0, t1, now):
    """Describe where a sounding's slot and capture start lie from now, for the schedule log."""
    if now > t1:
        return "recording started %.0f s ago, joining late" % (now - t1)
    if now > t0:
        return "slot began %.0f s ago, recording in %.0f s" % (now - t0, t1 - now)
    return "%.0f s away" % (t0 - now)


def enough_disk(root, need_bytes, floor_bytes, log):
    try:
        free = shutil.disk_usage(root).free
    except OSError as exc:
        log("  cannot check free space on %s: %s" % (root, exc))
        return True                     # do not refuse to work over this
    if free >= need_bytes + floor_bytes:
        return True
    log("  *** NOT ENOUGH DISK: %.1f GB free; this capture needs %.0f MB on"
        % (free / 2 ** 30, need_bytes / 2 ** 20))
    log("  *** top of a %.1f GB floor. Skipping this sounding."
        % (floor_bytes / 2 ** 30))
    log("  *** A station at rep=300 writes about 23 GB a day. Move captures")
    log("  *** off, or lower --min-free-gb if you know what you are doing.")
    return False


def load_sidecar_builder(log):
    """Import python/lfp_products.py, or explain why the sidecar is skipped."""
    here = os.path.dirname(os.path.abspath(__file__))
    lib = os.path.normpath(os.path.join(here, os.pardir, "python"))
    if lib not in sys.path:
        sys.path.insert(0, lib)
    try:
        import lfp_products
        return lfp_products
    except Exception as exc:
        log("  no sidecars: %s" % exc)
        return None


def load_archive_writer(log):
    """Import python/h5_archive.py, or say once why there will be no archive.

    Checked at start rather than per capture. The archive is what makes the
    capture disposable, so an operator who has turned .lfs off needs to find
    out that h5py is missing before 288 soundings have gone through, not
    after.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    lib = os.path.normpath(os.path.join(here, os.pardir, "python"))
    if lib not in sys.path:
        sys.path.insert(0, lib)
    try:
        import h5_archive
        h5_archive._h5py()          # raises with the apt-get line if absent
        return h5_archive
    except Exception as exc:
        log("  no .h5 archive: %s" % exc)
        return None


def load_echo_writer(log):
    """Import python/echo_window.py, or say once why there will be no window.

    Without it the capture can still go once the archive verifies, as it did
    before the window existed; what is lost is the voltage, not the sounding.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    lib = os.path.normpath(os.path.join(here, os.pardir, "python"))
    if lib not in sys.path:
        sys.path.insert(0, lib)
    try:
        import echo_window
        echo_window._h5py()
        return echo_window
    except Exception as exc:
        log("  no echo window: %s" % exc)
        return None


def _pruner():
    """tools/prune_lfs.py, which holds the conditions on deleting a capture."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import prune_lfs
    return prune_lfs


def cut_echo_window(lfs_path, h5_path, writer, log, full=False):
    """Append the echo window to the archive. True when the capture may go.

    The archive keeps power only, and the capture is the last copy of the
    voltage, so a window that failed -- to be written, or to verify against
    the capture -- holds the capture back. A sounding with no echo and no
    usable path has nothing to keep, and does not. With `full`, the window is
    the whole band, undecimated: the capture's voltage sample for sample, so
    the archive alone replaces it.

    The decision is prune_lfs.cut_window's, the same one the retention sweep
    and the pruner make, so a capture is released by one rule however it goes.
    """
    began = time.time()
    try:
        ok, why, report = _pruner().cut_window(lfs_path, h5_path, writer,
                                               full=full)
    except Exception as exc:
        ok, why, report = False, "echo window failed (%s)" % exc, None
    if not ok:
        log("  *** keeping the capture: %s" % why)
        return False
    if report is None:
        log("  window    none: %s" % why)
        return True
    if report.get("status") == "written":
        log("  window    %.0f-%.0f km, %.1f Hz (/%d), %.2f MB, verified%s (%.1f s)"
            % (report["lo_km"], report["hi_km"], report["sr_hz"],
               report["decimation"], report["bytes"] / 1e6,
               ", TRUNCATION SUSPECTED" if report["truncated_suspect"] else "",
               time.time() - began))
    return True


def drop_capture(lfs_path, h5_path, archive, log):
    """Delete the capture, but only against an archive that opens and reads.

    The archive was written seconds ago by this process, so re-opening it
    looks redundant -- and is not. What is being checked is not that write()
    returned, but that the bytes reached the disk in a state another program
    can read: a full filesystem, an interrupted flush or a half-written
    chunk all leave a file of plausible size that h5py then refuses. The
    capture is the one artifact here that cannot be rebuilt, so the cost of
    being wrong is asymmetric and the check is cheap.
    """
    sound, why = archive.is_sound(h5_path)
    if not sound:
        log("  *** keeping the capture: %s is not readable (%s)"
            % (os.path.basename(h5_path), why))
        return False
    try:
        freed = os.path.getsize(lfs_path)
        os.remove(lfs_path)
    except OSError as exc:
        log("  *** could not delete %s: %s" % (os.path.basename(lfs_path), exc))
        return False
    log("  capture   deleted, %.1f MB freed (archive verified)" % (freed / 1e6))
    return True


def sweep_retention(outroot, keep_hours, log, writer=None, full=False):
    """Delete captures that have aged out of the operator's keep window.

    Between soundings, where there is a whole repetition period of idle time
    and nothing else wants the disk. Delegated to prune_lfs so that the
    conditions on deleting a capture are written down once. `writer` and
    `full` are the sounder's echo window: with one, an aged capture goes only
    once its window is in the archive.
    """
    try:
        prune_lfs = _pruner()
    except Exception as exc:
        log("  *** retention sweep unavailable: %s" % exc)
        return
    try:
        prune_lfs.sweep_aged(outroot, keep_hours, log=log, writer=writer,
                             full=full)
    except Exception as exc:
        # Never fatal. A sweep that fails costs disk; a sweep that stops the
        # station costs soundings, and only one of those can be caught up on.
        log("  *** retention sweep failed: %s" % exc)


class Publication:
    """What a station makes of a finished capture, whichever radio took it.

    The sidecar, the .h5 archive and its echo window, and the fate of the
    80 MB capture afterwards. Kept in one place so that every receiver obeys
    the same keep and delete rules the operator chose in the dialog.

    The two safety rules are both here rather than at the delete site, so
    that a station can never be configured into throwing captures away with
    nothing behind them: no archive writer means no deletion, and no sidecar
    builder means no deletion either.

    How long a kept capture is kept for is one number, because "keep" and
    "keep for a while" are the same decision at different settings:

      keep_lfs off              delete as soon as the archive verifies
      keep_lfs on,  hours = 0   keep indefinitely
      keep_lfs on,  hours > 0   keep that long, then delete

    The window is swept between soundings rather than on a timer, so that the
    setting the operator chose in the dialog is the setting that acts.
    prune_lfs.py remains for the other axis -- disk pressure -- and shares
    classify() with this, so the two cannot disagree about one capture.
    """

    def __init__(self, opts, cfg, outroot, log):
        self.cfg = cfg
        self.outroot = outroot
        self.log = log
        self.products = load_sidecar_builder(log) if opts.sidecar else None
        self.want_h5 = (bool(cfg.get("h5_archive", True))
                        and self.products is not None
                        and not getattr(opts, "no_h5", False))
        self.keep_lfs = (bool(cfg.get("keep_lfs", False))
                         or getattr(opts, "keep_lfs", False))
        self.keep_hours = float(cfg.get("keep_lfs_hours", 0.0) or 0.0)
        if getattr(opts, "keep_lfs", False):
            self.keep_hours = 0.0
        self.archive = load_archive_writer(log) if self.want_h5 else None
        if self.want_h5 and self.archive is None:
            self.want_h5 = False
        # The echo window rides in the archive, so it exists only where one
        # does. save_raw_voltage widens it to the whole band: chirpsounder2's
        # name for keeping the full voltage, about 69 MB a capture in the .h5.
        self.save_raw = bool(cfg.get("save_raw_voltage", False))
        self.echo = (load_echo_writer(log)
                     if self.want_h5 and (self.save_raw
                                          or bool(cfg.get("echo_window", True)))
                     else None)
        if not self.want_h5 and not self.keep_lfs:
            self.keep_lfs = True
            self.keep_hours = 0.0
            log("  *** keeping the .lfs captures after all: without a .h5 archive")
            log("  *** deleting them would leave only the gated sidecar, which")
            log("  *** cannot be reprocessed.")

    def announce(self, sr, dec, sounders):
        log = self.log
        if self.products:
            log("  writing .lfp sidecars beside each capture")
            for s in sounders:
                fft, pad, overlap = product_grid(
                    self.cfg, s, self.products.IONO_PAD_DEFAULT,
                    self.products.IONO_OVERLAP_DEFAULT)
                sweep = float(s.get("rate") or 0) * fft / (sr / dec)
                cell = ("%.0f kHz x %.1f km a cell" % (sweep / 1e3, 3e5 / sweep)
                        if sweep > 0 else "no rate")
                log("    %-12s FFT %5d: %s; picture x%d delay, x%d frequency"
                    % (s["name"], fft, cell, pad, overlap))
        if not self.keep_lfs:
            lfs_says = "lfs deleted once archived"
        elif self.keep_hours > 0:
            lfs_says = "lfs kept %g h" % self.keep_hours
        else:
            lfs_says = "keeping lfs"
        log("  formats  %s"
            % ", ".join(["h5" if self.want_h5 else "no h5",
                         ("full voltage" if self.save_raw else "echo window")
                         if self.echo else "no echo window",
                         "lfp" if self.products else "no lfp", lfs_says]))
        if self.keep_lfs and self.keep_hours > 0:
            # Worth saying in GB, because hours do not mean anything next to
            # a disk and 23 GB a day does.
            log("           about %.1f GB of captures at rep=300"
                % (self.keep_hours * 288.0 / 24.0 * 0.080))

    def publish(self, path, sounder):
        """Build the sidecar and archive for a complete capture, then let the
        capture go if the rules allow it. Never raises: a failed sidecar costs
        one picture, a raised one would cost the station."""
        if not self.products:
            return
        cfg = self.cfg
        log = self.log
        h5_window = None
        if self.want_h5:
            h5_window = (float(cfg.get("h5_range_lo_km", 0.0)),
                         float(cfg.get("h5_range_hi_km", 8000.0)))
        try:
            began = time.time()
            status(sounder["name"], "writing")
            # Whatever the console set in config.ini reaches us through
            # chirp_config.py, so a sidecar built here matches what the
            # console would have produced itself.
            fft, pad, overlap = product_grid(
                cfg, sounder, self.products.IONO_PAD_DEFAULT,
                self.products.IONO_OVERLAP_DEFAULT)
            out, size, h5_out = self.products.build_one(
                path, fft_count=fft, quiet=True,
                obj_w=int(cfg.get("obj_size_horizontal", 9)),
                obj_h=int(cfg.get("obj_size_vertical", 3)),
                obj_level=float(cfg.get("obj_level", 11.0)),
                iono_mode=str(cfg.get("iono_mode", "gated")),
                iono_pad=pad, iono_overlap=overlap,
                h5_archive_km=h5_window)
            raw = os.path.getsize(path)
            log("  sidecar   %s  %.1f kB  (%.0fx smaller, %.1f s)"
                % (os.path.basename(out), size / 1024.0,
                   raw / float(size or 1), time.time() - began))
            if h5_out:
                log("  archive   %s  %.2f MB  (%.0fx smaller)"
                    % (os.path.basename(h5_out),
                       os.path.getsize(h5_out) / 1e6,
                       raw / float(os.path.getsize(h5_out) or 1)))
            released = True
            if h5_out and self.echo is not None:
                released = cut_echo_window(path, h5_out, self.echo, log,
                                           full=self.save_raw)
            if h5_out and not self.keep_lfs and released:
                drop_capture(path, h5_out, self.archive, log)
            elif self.keep_lfs and self.keep_hours > 0:
                sweep_retention(self.outroot, self.keep_hours, log,
                                writer=self.echo, full=self.save_raw)
        except Exception as exc:
            log("  *** sidecar failed: %s" % exc)


def lfs_header(cfg, sounder, t0, sr, dec, whiten, duration):
    """The 512-byte .lfs header for one sounding at this station."""
    rx = cfg.get("rx_station", {"name": "", "lat": 0.0, "lon": 0.0})
    if not sounder.get("f0"):
        duration = int(sounder["dur"])
    return pack_lfs_header(
        sounder["name"], sounder["lat"], sounder["lon"],
        rx.get("name", ""), rx.get("lat", 0.0), rx.get("lon", 0.0),
        int(t0), sounder["chirpt"], float(sounder["cf"]), duration,
        float(sounder["rate"]), sounder["rep"],
        sounder.get("rmin", 0), sounder.get("rmax", 5000), dec, sr,
        whiten, cfg.get("whiten_len", 8192), cfg.get("whiten_n", 20000))


def run_live(opts, cfg, sounders):
    import signal as signal_module

    soapy = bool(getattr(opts, "soapy", ""))
    for sounder in sounders:
        if not soapy and sounder["cf"] == "auto":
            print("%s: cf='auto' requires HackRF." % sounder["name"])
            return 2

    sr = float(cfg["sample_rate"])
    dec = int(cfg["dec"])
    outroot = opts.outdir or cfg.get("data_dir", ".")
    os.makedirs(outroot, exist_ok=True)
    log = Logger(outroot)

    first = sounders[0]
    if soapy:
        initial = recording_windows(sounders, sr, opts.duration, log)
        if not initial:
            return 2
        first, _, _ = next(retuned_windows(initial, sr, outroot, time.time()))
    log("sounder    %s%s"
        % (", ".join(s["name"] for s in sounders),
           "" if len(sounders) == 1 else "  (whichever is due first)"))
    band_bottom = first["cf"] - sr / 2
    sweep_start = first.get("f0") or band_bottom
    log("  centre   %.3f MHz, sweeping %.3f -> %.3f MHz at %g kHz/s"
        % (first["cf"] / 1e6, sweep_start / 1e6,
           (sweep_start + first["dur"] * first["rate"]) / 1e6, first["rate"] / 1e3))
    log("  sampling %.3f MS/s, dec %d -> %.0f Hz out" % (sr / 1e6, dec, sr / dec))
    log("  archive  %s" % outroot)
    if opts.duration:
        log("  duration %g s requested for a test" % opts.duration)

    radio = (SoapyRadio if soapy else Radio)(opts, cfg, float(first["cf"]))
    windows = recording_windows(sounders, radio.sr, opts.duration, log)
    if not windows:
        return 2

    publication = Publication(opts, cfg, outroot, log)
    publication.announce(radio.sr, dec, [s for s, _, _ in windows])
    if not soapy and not opts.no_gpsdo:
        radio.discipline(log)
        if getattr(opts, "gpsdo_offset_file", ""):
            radio.offset(log)
    # Say it here rather than leave UHD's warning to be scrolled past. This has
    # caught the station twice: the limit is granted per session, so a sounder
    # started from a terminal that never had it runs without real-time
    # priority even though the group and the limits file are both correct.
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_RTPRIO)
        if hard == 0 and not soapy:
            log("  *** RLIMIT_RTPRIO is 0 in this shell, so UHD cannot raise")
            log("  *** its receive thread priority -- expect overflows. Fix it")
            log("  *** for this shell and anything it starts:")
            log("  ***     sudo prlimit --pid $$ --rtprio=99")
            log("  *** (pam_limits grants it per session; a shell that never")
            log("  *** had it does not inherit it from anywhere.)")
    except Exception:
        pass

    log("  %d receive buffers of %d samples, dechirp on %s"
        % (radio.nbuf, radio.spb,
           "a worker thread" if opts.threads else "the receive thread"))

    stop = {"now": False}

    def on_signal(signum, _frame):
        if stop["now"]:                 # a second one means "now, really"
            log("second signal -- exiting immediately")
            raise SystemExit(130)
        stop["now"] = True
        log("signal %d received; finishing and stopping" % signum)

    signal_module.signal(signal_module.SIGINT, on_signal)
    signal_module.signal(signal_module.SIGTERM, on_signal)

    limit = opts.count if opts.count else (0 if opts.loop else 1)
    floor_bytes = int(opts.min_free_gb * 2 ** 30)
    done = 0
    clean = 0
    worst = 0
    skips = 0
    failures = 0
    after_slots = {}

    while not stop["now"]:
        now = time.time()
        current_windows = windows
        if soapy:
            radio.refresh_offset(log)
            now = radio.host_ns() / NS_PER_SECOND
            current_windows = retuned_windows(windows, radio.sr, outroot, now)
        sounder, t0, t1, dur = pick_next(current_windows, now=now, after_slots=after_slots)
        after_slots[sounder["name"]] = t0
        need = LFS_TOTAL + int((radio.sr / dec) * dur) * 8

        stamp = time.gmtime(t0)
        day = time.strftime("%Y.%m.%d", stamp)
        name = "%s_%04d%02d%02d_%02d%02d%02d.lfs" % (
            sounder["name"], stamp.tm_year, stamp.tm_mon, stamp.tm_mday,
            stamp.tm_hour, stamp.tm_min, stamp.tm_sec)
        outdir = os.path.join(outroot, day)

        log("")
        log("%s at %s UTC (%s) -> %s/%s"
            % (sounder["name"],
               time.strftime("%Y-%m-%d %H:%M:%S", stamp),
               countdown(t0, t1, now if soapy else time.time()), day, name))
        if t1 != t0:
            log("  recording starts %.3f s after the scheduled slot" % (t1 - t0))
        status(sounder["name"], "waiting", int(t1), int(t1 + dur))

        if not enough_disk(outroot, need, floor_bytes, log):
            skips += 1
            if skips >= 3:
                log("  *** three windows skipped for want of disk. Stopping:")
                log("  *** nothing here will free space, and a sounder that")
                log("  *** silently records nothing is worse than one that")
                log("  *** stops and says why.")
                worst = max(worst, 2)
                break
            # Sit out this window rather than spinning: the next one is a whole
            # repetition period away and nothing will have changed before then.
            while time.time() + (radio.offset if soapy else 0) < t1 + dur and not stop["now"]:
                time.sleep(1.0)
            continue
        skips = 0

        try:
            os.makedirs(outdir, exist_ok=True)
        except OSError as exc:
            log("  *** cannot create %s: %s" % (outdir, exc))
            worst = max(worst, 2)
            break

        try:
            result = capture_one(radio, opts, cfg, sounder, t0, t1, dur,
                                 os.path.join(outdir, name), log, stop)
        except SoapyTimingError as exc:
            log("  *** %s" % exc)
            status(sounder["name"], "failed", 0, 0)
            return 2
        except Exception as exc:
            # One bad sounding must not end an unattended run -- but it must
            # not be retried instantly either. pick_next returns the same t0
            # until that window has passed, so without waiting this retries
            # thousands of times a second and fails identically every time.
            log("  *** capture raised: %s" % exc)
            if isinstance(exc, PermissionError):
                log("  *** The archive is not writable by this user. Captures")
                log("  *** made earlier under sudo leave root-owned day")
                log("  *** directories behind:")
                log("  ***     sudo chown -R $USER: %s" % outroot)
            status(sounder["name"], "failed", 0, 0)
            worst = max(worst, 2)
            done += 1
            failures += 1
            if failures >= 3:
                log("")
                log("*** three soundings in a row produced no data. Stopping.")
                break
            if limit and done >= limit:
                break
            # Sit out the rest of this window rather than hammering it.
            while time.time() + (radio.offset if soapy else 0) < t1 + dur and not stop["now"]:
                time.sleep(1.0)
            continue

        if result["aborted"] and result["got"] == 0:
            log("  stopped before the sounding began")
            break

        rc = report(result, opts, radio.sr if soapy else sr, dec, log)

        # The sidecar is what anything downstream actually reads, and there is
        # a whole repetition period of idle time to build it in. Doing it here
        # means the console never has to touch the 80 MB capture.
        if rc <= 1 and not result["incomplete"]:
            publication.publish(result["path"], sounder)

        # After the sidecar, so the panel reads capturing -> products -> result
        # rather than announcing a verdict and then going quiet for a second.
        status(sounder["name"],
               {0: "clean", 1: "degraded"}.get(rc, "failed"),
               result["overflows"], result["got"])

        worst = max(worst, rc)
        done += 1
        if rc == 0:
            clean += 1
        # Only a capture that did not happen counts toward stopping. A complete
        # sounding with overflows is degraded, not failed -- it is a full file
        # that still shows a trace, and halting the sounder over it throws away
        # the good captures either side.
        if rc >= 2:
            failures += 1
            # Rebuild the stream before trying again. The observed failure is
            # not a bad sounding but a wedged receiver: one capture stalls for
            # tens of seconds, and every capture after it times out with no
            # samples at all until the guard stops the station. Three lost
            # soundings became a dead station overnight.
            if not soapy:
                try:
                    radio.reset_stream(log)
                except Exception as exc:
                    log("  *** could not rebuild the receive stream: %s" % exc)
            if failures >= 3:
                if soapy:
                    log("  *** %s produced three failed soundings in a row" % radio.label)
                    return 2
                log("")
                log("*** three soundings in a row produced no data. Stopping.")
                log("*** Whatever is wrong is not going to fix itself, and")
                log("*** every further attempt leaves another .partial file.")
                log("*** If the messages above name a clock, this host and the")
                log("*** radio disagree about the time; if they say timeout")
                log("*** with no samples at all, the radio has most likely")
                log("*** stopped answering and wants a power cycle -- the")
                log("*** receive stream was already rebuilt between attempts")
                log("*** and that did not clear it.")
                worst = max(worst, 2)
                break
        else:
            failures = 0
        if limit and done >= limit:
            break

    if done > 1 or opts.loop or opts.count:
        log("")
        log("%d sounding%s, %d clean" % (done, "" if done == 1 else "s", clean))
    if done == 1 and worst == 0:
        log("")
        log("  point the console at %s" % outroot)
    return worst


def pps_latched(latched, gps):
    """Whether the radio's clock took the time set at the last PPS edge.

    The GPSDO's time sensor is read after the edge and has usually moved on
    by a second, so a latch one second behind it is the normal case. A radio
    that never saw the edge still counts from boot, far from either.
    """
    return abs(latched - gps) < 2.5


class UsrpTime:
    """UTC read from a USRP's GPSDO, for a receiver with no time input.

    A HackRF cannot take a PPS, so its sounding has no hardware epoch of its
    own. An N210 on the same LAN holds GPS time and can be read over UHD; the
    median of a few reads gives the offset between that UTC and this host's
    clock, which is then used to schedule the HackRF and to stamp t0.

    The accuracy is the UHD round-trip on this link -- a millisecond or so --
    which is far better than an undisiplined host clock and independent of NTP.
    """

    def __init__(self, args, log):
        self.valid = False
        self.offset = 0.0
        try:
            import uhd
        except ImportError:
            log("  *** --time-from-usrp: python3-uhd is not installed")
            return
        dev = args if "addr=" in args else "addr=" + args
        try:
            self.u = uhd.usrp.MultiUSRP(dev)
        except Exception as exc:
            log("  *** --time-from-usrp: cannot open %s: %s" % (dev, exc))
            return
        locked = False
        try:
            locked = str(self.u.get_mboard_sensor("gps_locked", 0).value).lower() == "true"
        except Exception as exc:
            log("  *** --time-from-usrp: GPSDO unreadable: %s" % exc)
        if not locked:
            log("  *** --time-from-usrp: GPSDO not locked; using this host's clock")
            return
        try:
            gt = int(float(self.u.get_mboard_sensor("gps_time", 0).value))
            self.u.set_time_next_pps(uhd.types.TimeSpec(gt + 1))
            time.sleep(1.2)
        except Exception as exc:
            log("  *** --time-from-usrp: could not set the radio clock: %s" % exc)
            return
        try:
            latched = self.u.get_time_last_pps().get_real_secs()
            gt = float(self.u.get_mboard_sensor("gps_time", 0).value)
        except Exception as exc:
            log("  *** --time-from-usrp: cannot read back the PPS time: %s" % exc)
            return
        if not pps_latched(latched, gt):
            log("  *** --time-from-usrp: the radio latched %.0f at PPS but the"
                " GPSDO says %.0f; no PPS reached it, using this host's clock"
                % (latched, gt))
            return
        offs = []
        for _ in range(7):
            try:
                offs.append(self.u.get_time_now().get_real_secs() - time.time())
            except Exception:
                pass
            time.sleep(0.05)
        if not offs:
            log("  *** --time-from-usrp: the radio clock is unreadable; using"
                " this host's clock")
            return
        offs.sort()
        self.offset = offs[len(offs) // 2]
        self.valid = True
        log("  time     GPSDO is %+.6f s from this host (median of %d reads)"
            % (self.offset, len(offs)))

    def now(self):
        return time.time() + self.offset


def capture_fraction(size, wanted):
    """How much of a HackRF capture is on disk, for the console's progress bar.

    hackrf_transfer writes two signed bytes per complex sample; the file can
    overrun the request by a buffer, so the fraction stops at one.
    """
    return min(1.0, size / 2.0 / wanted)


def stream_epoch(probes, sr):
    """When the first HackRF sample was taken, from (time, bytes on disk) probes.

    hackrf_transfer has no timestamps, so the capture file is watched instead.
    Bytes reach the disk no earlier than their samples were taken, so every
    probe bounds the start from above by its time less the samples it holds.
    The smallest bound over a whole capture is the tightest one: it discards
    the jitter of USB transfers and buffered writes, leaving only the constant
    part of that delay.
    """
    if not probes:
        raise ValueError("no capture-size probes, so the stream start is unknown")
    return min(t - size / 2.0 / sr for t, size in probes)


class RawDechirp:
    """A .lfs dechirped from a hackrf_transfer capture while it still grows.

    The console draws a live ionogram by following a .lfs as it lengthens, so
    the HackRF path writes one during the capture rather than after it. Sample
    `start` of the raw file is t1, the first sample of the recording, and the
    .lfs stops after `want` output samples, one sounding's worth. Work is done
    in steps of `step` input samples, so a call never holds up the size probes
    that time the stream for longer than one step takes.
    """

    def __init__(self, raw, path, header, sr, rate, dec, start, want, step=1 << 22):
        self.source = open(raw, "rb")
        self.sink = open(path, "wb")
        self.sink.write(header)
        self.sink.flush()
        self.dech = Dechirper(sr, -sr / 2.0, rate, dec)
        self.pos = int(start)
        self.left = int(want)
        self.want = int(want)
        self.step = int(step)

    def advance(self, size, final):
        """Dechirp what the capture holds up to `size` bytes: one step of it,
        or all of it once the capture has ended."""
        while self.left > 0:
            count = size // 2 - self.pos
            if count <= 0 or (not final and count < self.step):
                return
            count = min(count, self.step)
            self.source.seek(2 * self.pos)
            pair = np.frombuffer(self.source.read(2 * count), dtype=np.int8)
            count = len(pair) // 2
            if count == 0:
                return
            seg = pair[:2 * count].astype(np.float32).reshape(-1, 2)
            out = self.dech.feed((seg[:, 0] + 1j * seg[:, 1]).astype(np.complex64))
            out = out[:self.left]
            out.tofile(self.sink)
            self.sink.flush()
            self.left -= len(out)
            self.pos += count
            if not final:
                return

    def written(self):
        return self.want - self.left

    def close(self):
        self.source.close()
        self.sink.close()


def scratch_dir(candidates):
    """Where hackrf_transfer writes its raw capture: the first of `candidates`
    that exists and is writable, else the last one.

    A capture on disk is flushed by the kernel about 30 s after it is written,
    and while ext4 writes a gigabyte out, hackrf_transfer's write blocks long
    enough for the HackRF to drop samples (issue #14). Memory (/dev/shm) has no
    such flush, so it comes first.
    """
    for path in candidates:
        if os.path.isdir(path) and os.access(path, os.W_OK):
            return path
    return candidates[-1]


def sweep_scratch(workdir):
    """Remove captures and logs that stopped runs left in `workdir`.

    The console stops the sounder with SIGTERM and then SIGKILL, so a run can
    end without deleting its raw file. In /dev/shm one leftover 8 GB file is
    enough to cut every following capture short (issue #19). Files of a
    process that is still running are kept.
    """
    removed = []
    for name in sorted(os.listdir(workdir)):
        found = re.match(r"hackrf-(\d+)\.(cs8|log)$", name)
        if found is None or alive(int(found.group(1))):
            continue
        try:
            os.remove(os.path.join(workdir, name))
            removed.append(name)
        except OSError:
            pass
    return removed


def alive(pid):
    """Whether a process with this id exists."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def hackrf_tail(path, lines=5):
    """The last lines hackrf_transfer wrote, for a failure message."""
    try:
        with open(path, errors="replace") as f:
            return [line.rstrip() for line in f.readlines()[-lines:] if line.strip()]
    except OSError:
        return []


def previous_echo_top(outroot, station, now):
    """Read the latest published echo top for this station in Hz."""
    cutoff = time.strftime("%Y%m%d_%H%M%S", time.gmtime(now))
    day_pattern = re.compile(r"\d{4}\.\d{2}\.\d{2}")
    file_pattern = re.compile(re.escape(station) + r"_(\d{8}_\d{6})\.(lfp|lfs)")
    try:
        with os.scandir(outroot) as entries:
            days = [entry.name for entry in entries
                    if day_pattern.fullmatch(entry.name) and entry.is_dir()
                    and entry.name.replace(".", "") <= cutoff[:8]]
        for day in sorted(days, reverse=True):
            directory = os.path.join(outroot, day)
            with os.scandir(directory) as entries:
                candidates = ((match[1], match[2] == "lfp", entry.name)
                              for entry in entries
                              if (match := file_pattern.fullmatch(entry.name))
                              and match[1][:8] == day.replace(".", "")
                              and match[1] <= cutoff and entry.is_file())
                latest = max(candidates, default=None)
            if latest is None:
                continue
            _, has_sidecar, filename = latest
            if not has_sidecar:
                return None
            lib = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "python")
            if lib not in sys.path:
                sys.path.insert(0, lib)
            from lfp import read_lfp
            meta, _ = read_lfp(os.path.join(directory, filename), header_only=True)
            top = meta["muf_mhz"]
            if meta["muf_index"] >= 0 and 0 < top < math.inf:
                return top * 1e6
            return None
    except (OSError, ValueError, ImportError):
        return None
    return None


def retuned_windows(windows, sr, outroot, now):
    """Resolve automatic bands and recalculate their capture windows."""
    for sounder, offset, duration in windows:
        if sounder["cf"] == "auto":
            f0, sweep_end, margin = auto_band_settings(sounder)
            echo_top = previous_echo_top(outroot, sounder["name"], now)
            cf = auto_centre(f0, sr, sweep_end, echo_top, margin)
            if echo_top is None:
                reason = "default band without a previous echo"
            else:
                echo = "previous echo top %.3f MHz" % (echo_top / 1e6)
                if cf == auto_centre(f0, sr, sweep_end):
                    reason = "default band for %s" % echo
                elif echo_top + margin > sweep_end:
                    reason = "sweep-end limit for %s" % echo
                else:
                    reason = "%.3f MHz above %s" % (margin / 1e6, echo)
            sounder = dict(sounder, cf=cf, auto_band_reason=reason)
            offset, length = recording_window(cf, sr, sounder["rate"], sounder["dur"], f0)
            duration = min(duration, length)
        yield sounder, offset, duration


def run_hackrf(opts, cfg, sounders):
    """The same schedule and file formats, captured with a HackRF One.

    The HackRF has no UHD driver, no PPS input and a 20 MS/s ceiling, so the
    USRP streaming loop is replaced wholesale: hackrf_transfer records a raw
    int8 IQ file, which is dechirped with the same Dechirper while it grows.
    Time comes from this host's clock, or from an N210's GPSDO with
    --time-from-usrp. The stream start is estimated from the growth of the
    capture file (see stream_epoch), which leaves the constant part of the
    USB and write latency in the delay axis; on the station laptop that is a
    fraction of a millisecond.
    """
    import signal as signal_module
    import subprocess

    sr = float(cfg["sample_rate"])
    dec = int(cfg["dec"])

    if sr > HACKRF_MAX_RATE:
        print("HackRF One samples at most 20 MS/s; this config asks for %.3f MS/s."
              % (sr / 1e6))
        print("Lower the sample rate and rebuild chirp_config.py.")
        return 2
    if sr < 2e6:
        print("HackRF One cannot sample below 2 MS/s; config asks for %.3f MS/s."
              % (sr / 1e6))
        return 2

    outroot = opts.outdir or cfg.get("data_dir", ".")
    os.makedirs(outroot, exist_ok=True)
    log = Logger(outroot)
    windows = recording_windows(sounders, sr, opts.duration, log)
    if not windows:
        return 2
    sounders = [s for s, _, _ in windows]
    workdir = opts.hackrf_workdir or scratch_dir(
        ("/dev/shm", os.path.expanduser("~/captures")))
    os.makedirs(workdir, exist_ok=True)
    stale = sweep_scratch(workdir)
    raw = os.path.join(workdir, "hackrf-%d.cs8" % os.getpid())
    chatter = os.path.join(workdir, "hackrf-%d.log" % os.getpid())

    first = sounders[0]
    log("backend   HackRF One via hackrf_transfer")
    if first["cf"] != "auto":
        log("  centre   %.3f MHz, sweep reference from %.3f MHz"
            % (first["cf"] / 1e6, (first["cf"] - sr / 2) / 1e6))
    log("  sampling %.3f MS/s, dec %d -> %.0f Hz out" % (sr / 1e6, dec, sr / dec))
    for s in sounders:
        span = float(s["rate"]) * float(s["dur"])
        flag = "  *** WIDER THAN THE BAND" if not s.get("f0") and span > sr + 1e-3 else ""
        log("  station  %-12s rate %g kHz/s, dur %g s -> %.2f MHz sweep%s"
            % (s["name"], s["rate"] / 1e3, s["dur"], span / 1e6, flag))
    log("  gain     LNA %d dB, VGA %d dB, RF amp %s"
        % (opts.hackrf_gain, opts.hackrf_vga,
           "on" if opts.hackrf_amp else "off"))
    utc = None
    if getattr(opts, "time_from_usrp", ""):
        utc = UsrpTime(opts.time_from_usrp, log)
    if utc is not None and utc.valid:
        log("  timing   UTC from the USRP GPSDO at %s; the HackRF is the"
            % opts.time_from_usrp)
        log("           receiver, and t0 is scheduled against real UTC")
    else:
        log("  timing   host clock -- no GPSDO/PPS on a HackRF, so the delay")
        log("           axis is good to this host's clock (1 ms ~ 300 km)")
    log("  scratch  %s" % raw)
    if stale:
        log("  scratch  removed %s left by stopped runs" % ", ".join(stale))

    def now_utc():
        return utc.now() if (utc is not None and utc.valid) else time.time()

    publication = Publication(opts, cfg, outroot, log)
    publication.announce(sr, dec, sounders)

    stop = {"now": False}

    def on_signal(signum, _frame):
        if stop["now"]:
            raise SystemExit(130)
        stop["now"] = True
        log("signal %d received; stopping after this sounding" % signum)

    signal_module.signal(signal_module.SIGINT, on_signal)
    signal_module.signal(signal_module.SIGTERM, on_signal)

    lead = max(0.0, float(getattr(opts, "hackrf_lead", 2.0)))
    limit = opts.count if opts.count else (0 if opts.loop else 1)
    stall = 5.0
    drift = 5e-5
    done = 0
    worst = 0
    auto_band = any(s["cf"] == "auto" for s in sounders)
    after_slots = {}
    while not stop["now"]:
        if auto_band:
            now = now_utc()
            current = list(retuned_windows(windows, sr, outroot, now))
        else:
            current = windows
        # --duration means "one short test run now", not "wait for the next
        # scheduled slot" -- otherwise testing would wait up to a whole rep.
        # The start still has to be far enough ahead for the lead to fit.
        if opts.duration:
            sounder, offset, dur = current[0]
            t1 = now_utc() + lead + 1.0
            t0 = t1 - offset
        else:
            sounder, t0, t1, dur = pick_next(current, now=now_utc(), after_slots=after_slots, lead=3)
            if "auto_band_reason" in sounder:
                after_slots[sounder["name"]] = t0
        stamp = time.gmtime(t0)
        day = time.strftime("%Y.%m.%d", stamp)
        name = "%s_%04d%02d%02d_%02d%02d%02d.lfs" % (
            sounder["name"], stamp.tm_year, stamp.tm_mon, stamp.tm_mday,
            stamp.tm_hour, stamp.tm_min, stamp.tm_sec)
        outdir = os.path.join(outroot, day)
        os.makedirs(outdir, exist_ok=True)
        path = os.path.join(outdir, name)

        log("")
        log("%s at %s UTC (%s) -> %s/%s"
            % (sounder["name"],
               time.strftime("%Y-%m-%d %H:%M:%S", stamp),
               countdown(t0, t1, now_utc()), day, name))
        if "auto_band_reason" in sounder:
            cf = sounder["cf"]
            log("  band     %.3f-%.3f MHz (centre %.3f MHz), %s"
                % ((cf - sr / 2) / 1e6, (cf + sr / 2) / 1e6, cf / 1e6,
                   sounder["auto_band_reason"]))
        if t1 != t0:
            log("  recording starts %.3f s after the scheduled slot" % (t1 - t0))
        status(sounder["name"], "waiting", int(t1), int(t1 + dur))

        # Start early and trim, rather than starting at t1 and living with the
        # ~0.6-0.8 s between process launch and the first captured sample.
        # The excess is discarded by sample count, so sample 0 lands on t1.
        while now_utc() < t1 - lead and not stop["now"]:
            time.sleep(0.05)
        if stop["now"]:
            break

        header = lfs_header(cfg, sounder, t0, sr, dec, False, dur)
        nsamp = int(sr * (dur + lead))
        want = int(sr * dur) // dec
        log("  capturing %g s + %.2f s lead (%d samples)" % (dur, lead, nsamp))
        status(sounder["name"], "capturing", "%.4f" % 0.0, 0)
        cmd = ["hackrf_transfer", "-r", raw,
               "-f", str(int(sounder["cf"])),
               "-s", str(int(sr)), "-n", str(nsamp),
               "-l", str(opts.hackrf_gain), "-g", str(opts.hackrf_vga),
               "-a", "1" if opts.hackrf_amp else "0"]
        try:
            os.remove(raw)
        except OSError:
            pass
        began = time.time()
        try:
            with open(chatter, "w") as sink:
                proc = subprocess.Popen(cmd, stdout=sink,
                                        stderr=subprocess.STDOUT)
        except FileNotFoundError:
            log("  *** hackrf_transfer not found:  sudo apt install hackrf")
            status(sounder["name"], "failed", 0, 0)
            return 2

        # Timestamp the samples by watching the capture grow: hackrf_transfer
        # has no timestamps of its own, and its stdio is buffered by a second.
        # Once t1 is on disk the .lfs is started from the estimate so far, so
        # the console can draw the sweep as it arrives.
        probes = []
        tick = 0.0
        last = (0, began)
        patience = max(5.0, lead + 3.0)
        live = None
        trim = 0
        fault = None
        while proc.poll() is None:
            try:
                size = os.path.getsize(raw)
            except OSError:
                size = 0
            moment = time.time()
            if size > last[0]:
                last = (size, moment)
                probes.append((now_utc(), size))
            elif moment - last[1] > (stall if last[0] else patience):
                fault = ("hackrf_transfer stalled at %d bytes" % last[0]
                         if last[0] else "hackrf_transfer wrote nothing")
                break
            if probes and live is None and probes[-1][0] > t1:
                trim = int(round((t1 - stream_epoch(probes, sr)) * sr))
                if trim < 0:
                    fault = ("stream began %.0f ms after band entry"
                             % (-trim / sr * 1e3))
                    break
                live = RawDechirp(raw, path, header,
                                  sr, float(sounder["rate"]), dec, trim, want)
            if live is not None:
                live.advance(size, False)
            if probes and probes[-1][0] - tick >= 1.0:
                tick = probes[-1][0]
                status(sounder["name"], "capturing",
                       "%.4f" % capture_fraction(size, nsamp), 0)
            time.sleep(0.002)
        if fault is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        rc = proc.wait()
        if fault is None and rc != 0:
            fault = "hackrf_transfer failed (rc=%d)" % rc
        if fault is None and live is None:
            fault = "the capture never reached band entry"

        if fault is None:
            final = int(round((t1 - stream_epoch(probes, sr)) * sr))
            log("  timing   stream start from %d size probes, %+.0f ms vs band entry"
                % (len(probes), -final / sr * 1e3))
            if final - trim > drift * sr:
                # The minimum only ever falls, so a later probe can move the
                # start earlier. Past the tolerance the live file is redone
                # from the scratch capture, which still holds every sample.
                log("  timing   start moved %.3f ms after the live dechirp began;"
                    " dechirping again" % ((final - trim) / sr * 1e3))
                live.close()
                live = RawDechirp(raw, path, header,
                                  sr, float(sounder["rate"]), dec, final, want)
            live.advance(os.path.getsize(raw), True)
            live.close()
            log("  captured in %.1f s; %d of %d dechirped samples"
                % (time.time() - began, live.written(), want))
            if live.written() < want:
                fault = "only %d of %d dechirped samples" % (live.written(), want)
        elif live is not None:
            live.close()
        try:
            os.remove(raw)
        except OSError:
            pass

        done += 1
        if fault is not None:
            log("  *** %s; nothing published" % fault)
            for line in hackrf_tail(chatter):
                log("  *** " + line)
            try:
                os.remove(path)
            except OSError:
                pass
            status(sounder["name"], "failed", 0, 0)
            worst = 2
        else:
            log("  wrote %s" % path)
            publication.publish(path, sounder)
            status(sounder["name"], "clean", 0, want)
        if limit and done >= limit:
            break

    return worst


def benchmark(opts):
    """How fast does the dechirp run on this machine, with no radio involved?

    The sounder needs 25 MS/s sustained. If this reports less, no amount of
    network tuning will help -- the CPU is the limit, and that is the whole
    question hanging over running chirpsounder1 on an old laptop.
    """
    sr, rate, dec = opts.rate, opts.chirp_rate, opts.dec
    spb = max(dec, (opts.spb // dec) * dec)
    print("=" * 66)
    print(" dechirp throughput, %d samples per block" % spb)
    print("=" * 66)

    # Rotate through a pool rather than reusing one array. Feeding the same
    # buffer repeatedly leaves it in cache and overstates the result -- which is
    # how an earlier version of this reported 2.3x on a host that then managed
    # 0.83x live. Real blocks arrive fresh from the network every time.
    pool = [(np.random.randn(spb) + 1j * np.random.randn(spb)).astype(np.complex64)
            for _ in range(8)]
    print("  input pool %.0f MB, cycled so nothing stays in cache"
          % (8 * spb * 8 / 1e6))

    d = Dechirper(sr, -sr / 2.0, rate, dec)
    d.feed(pool[0])                             # build the tables and scratch
    blocks = max(8, int(math.ceil(2.0 * sr / spb)))
    began = time.time()
    for i in range(blocks):
        d.feed(pool[i % len(pool)])
    elapsed = time.time() - began

    total = blocks * spb
    throughput = total / elapsed
    print()
    print("  processed %d samples in %.2f s" % (total, elapsed))
    print("  dechirp throughput  %.2f MS/s" % (throughput / 1e6))
    print("  needed              %.2f MS/s" % (sr / 1e6))
    print()
    margin = throughput / sr

    # Whitening runs ahead of the dechirp in the same worker thread, so the
    # two costs add. Measure the pair, because that sum is what has to clear
    # 25 MS/s before whiten=1 is safe to switch on for a live run.
    print("-" * 66)
    if _scipy_fft is None:
        print("  whitening: scipy missing, so whiten=1 would refuse to start.")
        print("             sudo apt-get install -y python3-scipy")
    else:
        print("  %d logical cores; the sounder runs receive, whitening and"
              % (os.cpu_count() or 1))
        print("  dechirp as three concurrent stages.")
        print()
        cores = os.cpu_count() or 1
        tried = {1, 2, opts.fft_workers}
        if cores >= 8:
            tried.add(4)                        # room for it; worth measuring
        for workers in sorted(w for w in tried if w <= cores):
            w = Whitener(opts.whiten_len, opts.whiten_n, workers=workers)
            d2 = Dechirper(sr, -sr / 2.0, rate, dec)
            d2.feed(w.feed(pool[0]))            # warm the tables

            # Serial: what one thread doing both would manage. Kept because it
            # is what the two costs add up to, and the gap to the pipelined
            # figure below is the whole reason the stages are split.
            began = time.time()
            for i in range(blocks):
                d2.feed(w.feed(pool[i % len(pool)]))
            serial = (blocks * spb) / (time.time() - began)

            # Pipelined: the arrangement capture_one actually uses. The
            # whitener feeds a bounded queue and the dechirp drains it, so the
            # rate is whichever stage is slower, not the sum of the two.
            w2 = Whitener(opts.whiten_len, opts.whiten_n, workers=workers)
            d3 = Dechirper(sr, -sr / 2.0, rate, dec)
            d3.feed(w2.feed(pool[0]))
            q = queue.Queue(maxsize=8)

            def drain():
                while True:
                    item = q.get()
                    if item is None:
                        return
                    d3.feed(item)

            th = threading.Thread(target=drain, daemon=True)
            th.start()
            began = time.time()
            for i in range(blocks):
                out = w2.feed(pool[i % len(pool)])
                if len(out):
                    q.put(out)
            q.put(None)
            th.join()
            piped = (blocks * spb) / (time.time() - began)

            print("  whiten(%d,%d), %d FFT thread%s"
                  % (opts.whiten_len, opts.whiten_n, workers,
                     " " if workers == 1 else "s"))
            print("      one thread, costs add : %6.2f MS/s   %.2fx"
                  % (serial / 1e6, serial / sr))
            print("      pipelined, own thread : %6.2f MS/s   %.2fx  <-- what runs"
                  % (piped / 1e6, piped / sr))
        print()
        print("  Whitening is optional and off by default. Enable it only if a")
        print("  pipelined line clears 1.0x with room to spare -- it buys about")
        print("  6 dB against strong carriers, and nothing at all if samples")
        print("  drop. Receiving needs a core of its own on top of these two.")
    print("-" * 66)
    print()
    print("  %.2fx real time for the dechirp alone." % margin)
    print()
    print("  This is not the whole story. Receiving costs real time too --")
    print("  UHD converts sc16 to complex float at 100 MB/s in, 200 MB/s out --")
    print("  and with --threads 1 that runs in parallel with this. The live")
    print("  figure is whichever of the two is slower, so treat this as an")
    print("  upper bound and trust the number the live run prints.")
    if margin < 1.2:
        print()
        print("  *** Under 1.2x here means the dechirp alone is marginal.")
        print("  *** Options, roughly in order of effort:")
        print("  ***   - close everything else; performance CPU governor")
        print("  ***   - larger --spb, fewer Python round trips per second")
        print("  ***   - move the mix-and-decimate inner loop into C")
    return 0 if margin >= 1.0 else 1


def repair_header(opts, cfg, sounder):
    """Put a header back on a capture that lost one.

    Captures written between the threading change and its fix are correct
    dechirped data with no 512-byte header, so the samples are worth keeping.
    Everything the header needs is recoverable: the schedule from the config,
    the start time from the filename the capture was given.
    """
    import re

    path = opts.repair
    with open(path, "rb") as fh:
        if fh.read(4) == b"LFSG":
            print("%s already has a header; nothing to do" % path)
            return 0

    base = os.path.basename(path)
    m = re.match(r"(?P<name>.+)_(?P<d>\d{8})_(?P<t>\d{6})\.lfs$", base)
    if not m:
        print("cannot read a timestamp from %s" % base)
        print("Expected <station>_<yyyyMMdd>_<hhmmss>.lfs")
        return 2
    d, t = m.group("d"), m.group("t")
    t0 = calendar.timegm((int(d[0:4]), int(d[4:6]), int(d[6:8]),
                          int(t[0:2]), int(t[2:4]), int(t[4:6]), 0, 0, 0))

    if sounder["cf"] == "auto":
        print("Cannot repair %s with cf='auto'. Set cf to the original tuning in Hz." % path)
        return 2

    size = os.path.getsize(path)
    if size % 8:
        print("%s is %d bytes, not a whole number of complex64 samples."
              % (path, size))
        print("It is not a headerless capture; leaving it alone.")
        return 2

    sr = float(cfg["sample_rate"])
    dec = int(cfg["dec"])
    try:
        _, duration = recording_window(sounder["cf"], sr, sounder["rate"],
                                       sounder["dur"], sounder.get("f0"))
    except ValueError as exc:
        print("Cannot repair %s because %s." % (path, exc))
        return 2

    samples = size // 8
    expected = int((sr / dec) * duration)
    print("  %s" % path)
    print("  %d samples, %.1f s at %.0f Hz (a full sounding is %d)"
          % (samples, samples / (sr / dec), sr / dec, expected))
    print("  start %s UTC, from the filename"
          % time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t0)))

    header = lfs_header(cfg, dict(sounder, name=m.group("name")), t0, sr, dec,
                        cfg.get("whiten", False), duration)

    tmp = path + ".repairing"
    with open(tmp, "wb") as out:
        out.write(header)
        with open(path, "rb") as src:
            shutil.copyfileobj(src, out, 1 << 22)
    os.replace(tmp, path)
    print("  header prepended; now %d bytes" % os.path.getsize(path))
    print("  check it:  python3 python/lfs_info.py %s" % path)
    return 0


def run_from_raw(opts):
    """Dechirp a raw complex64 recording -- for testing without the radio."""
    sr = opts.rate
    rate = opts.chirp_rate
    dec = opts.dec
    f0 = -sr / 2.0
    x = np.fromfile(opts.from_raw, dtype=np.complex64)
    print("  %d samples, %.3f s at %.3f MS/s" % (len(x), len(x) / sr, sr / 1e6))
    dech = Dechirper(sr, f0, rate, dec)
    whit = None
    if opts.whiten:
        whit = Whitener(opts.whiten_len, opts.whiten_n,
                        workers=opts.fft_workers)
        print("  whitening: nfft %d, navg %d" % (opts.whiten_len, opts.whiten_n))
    out = []
    step = 1 << 20
    for pos in range(0, len(x), step):
        blk = x[pos:pos + step]
        if whit is not None:
            blk = whit.feed(blk)
        if len(blk):
            out.append(dech.feed(blk))
    y = np.concatenate(out)
    y.tofile(opts.raw_out or "dechirped.c64")
    print("  wrote %d samples to %s"
          % (len(y), opts.raw_out or "dechirped.c64"))
    spec = np.abs(np.fft.fftshift(np.fft.fft(y * np.hanning(len(y)))))
    freqs = np.fft.fftshift(np.fft.fftfreq(len(y), dec / sr))
    peak = freqs[int(np.argmax(spec))]
    print("  strongest beat %+.1f Hz -> delay %.3f ms -> %.0f km group path"
          % (peak, -1000.0 * peak / rate, -3e5 * peak / rate))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--benchmark", action="store_true",
                    help="measure dechirp throughput on this machine, no radio")
    ap.add_argument("--from-raw", default="")
    ap.add_argument("--repair", default="",
                    help="prepend a header to a capture that lost one")
    ap.add_argument("--raw-out", default="")
    ap.add_argument("--whiten", action="store_true",
                    help="whiten before dechirping (--from-raw and --benchmark)")
    ap.add_argument("--whiten-len", type=int, default=8192,
                    help="whitening FFT length; the archive used 8192")
    ap.add_argument("--whiten-n", type=int, default=30000,
                    help="blocks averaged for the noise floor; the archive "
                         "used 30000. Small values wobble and blur the trace")
    ap.add_argument("--no-gap-fill", action="store_true",
                    help="do not zero-fill samples lost to an overflow. Off by "
                         "default: an unfilled gap shifts every later echo by "
                         "the duration lost, which cuts the ionogram dead at "
                         "whatever frequency the sweep had reached")
    ap.add_argument("--fft-workers", type=int, default=2,
                    help="threads for the whitening FFT (scipy releases the GIL)")
    ap.add_argument("--config", default="/tmp/out/chirp_config.py")
    ap.add_argument("--station", default="",
                    help="restrict to one sounder; default all of them")
    ap.add_argument("--loop", action="store_true",
                    help="keep sounding until stopped, instead of once")
    ap.add_argument("--count", type=int, default=0,
                    help="stop after this many soundings (implies looping)")
    ap.add_argument("--min-free-gb", type=float, default=5.0,
                    help="refuse to start a capture that would leave less free")
    ap.add_argument("--args", default="addr=192.168.10.3")
    ap.add_argument("--subdev", default="A:A")
    ap.add_argument("--outdir", default="")
    ap.add_argument("--duration", type=float, default=0.0,
                    help="override dur, for a short test run")
    ap.add_argument("--spb", type=int, default=625 * 1600,
                    help="samples per block; rounded to a multiple of dec")
    ap.add_argument("--buffers", type=int, default=16,
                    help="receive buffers in flight; each absorbs one block of "
                         "burst, so more of them ride out a busy moment")
    ap.add_argument("--threads", type=int, default=1,
                    help="1 = dechirp on a worker thread (default), 0 = inline")
    ap.add_argument("--no-gpsdo", action="store_true")
    ap.add_argument("--soapy", default="", metavar="DEVICE",
                    help="receive through SoapySDR using a timestamp-capable device or HTime trigger")
    ap.add_argument("--sample-rate", type=float, metavar="HZ",
                    help="override the configured live sample rate")
    ap.add_argument("--center-frequency", type=float, metavar="HZ",
                    help="override the configured live receiver center frequency")
    ap.add_argument("--gain", type=float, metavar="DB", help="set the UHD or SoapySDR RX gain")
    ap.add_argument("--antenna", default="", help="select the UHD or SoapySDR RX antenna")
    ap.add_argument("--gpsdo-offset-file", default="", metavar="PATH",
                    help="publish the live USRP GPSDO offset or read it for SoapySDR")
    ap.add_argument("--station-id", default="", help="override the receiving station name in capture products")
    ap.add_argument("--no-sidecar", dest="sidecar", action="store_false",
                    default=True,
                    help="do not write .lfp sidecars after each capture")
    # Overrides for the two format settings that normally arrive from the
    # console through chirp_config.py. Both are one-way: they can only make
    # the run keep more than the config asked for, never less, so a test run
    # started by hand cannot delete captures the config meant to keep.
    ap.add_argument("--keep-lfs", action="store_true",
                    help="keep the 80 MB .lfs captures regardless of the "
                         "config's keep_lfs setting")
    ap.add_argument("--no-h5", action="store_true",
                    help="do not write the chirpsounder2 .h5 archive. Implies "
                         "--keep-lfs, since nothing else could be reprocessed.")
    ap.add_argument("--rate", type=float, default=25e6, help="--from-raw only")
    ap.add_argument("--chirp-rate", type=float, default=100e3, help="--from-raw only")
    ap.add_argument("--dec", type=int, default=625, help="--from-raw only")
    ap.add_argument("--hackrf", action="store_true",
                    help="capture with a HackRF One via hackrf_transfer "
                         "(20 MS/s max) instead of UHD/USRP")
    ap.add_argument("--hackrf-gain", type=int, default=32,
                    help="HackRF LNA gain dB (0/8/16/24/32/40)")
    ap.add_argument("--hackrf-vga", type=int, default=20,
                    help="HackRF VGA gain dB (0..62, step 2)")
    ap.add_argument("--hackrf-amp", type=int, default=0,
                    help="HackRF RF amp 0=off 1=on (usually harmful below 30 MHz)")
    ap.add_argument("--hackrf-workdir", default=None,
                    help="where hackrf_transfer leaves its temporary capture; "
                         "default /dev/shm when writable, else ~/captures, "
                         "because a capture on disk drops samples while the "
                         "kernel flushes it")
    ap.add_argument("--hackrf-lead", type=float, default=2.0,
                    help="seconds to start hackrf_transfer before band entry; the "
                         "measured excess is trimmed so sample 0 lands at band entry. "
                         "Launch-to-stream was ~0.77 s on this host, so 2 s "
                         "leaves margin for a slower USB enumeration")
    ap.add_argument("--time-from-usrp", default="",
                    help="take UTC from this USRP's GPSDO (e.g. addr=192.168.10.2) "
                         "instead of the host clock, while the HackRF receives")
    opts = ap.parse_args()

    if opts.self_test:
        return self_test()
    if opts.benchmark:
        return benchmark(opts)
    if opts.from_raw:
        return run_from_raw(opts)
    if opts.soapy and (opts.hackrf or opts.time_from_usrp):
        ap.error("--soapy cannot be combined with --hackrf or --time-from-usrp")
    for value, flag in ((opts.sample_rate, "--sample-rate"), (opts.center_frequency, "--center-frequency")):
        if value is not None and not 0 < value < math.inf:
            ap.error("%s requires a positive finite value" % flag)

    if not os.path.exists(opts.config):
        print("no config at %s" % opts.config)
        print("The console writes it when you press START; its path is the")
        print("\"Konfiguraciya\" field in the parameters dialog.")
        return 2
    try:
        cfg = load_config(opts.config)
    except ConfigError as exc:
        print(exc)
        return 2
    sounders = all_sounders(cfg)
    if not sounders:
        print("%s defines 'sounders' but it is empty: %r"
              % (opts.config, cfg.get("sounders")))
        print("The console only emits a station whose schedule has active=true.")
        return 2
    if opts.station:
        matches = [s for s in sounders if s.get("name") == opts.station]
        if not matches:
            print("no sounder named %r; have: %s"
                  % (opts.station, ", ".join(s.get("name", "?") for s in sounders)))
            return 2
        sounders = matches
    if opts.repair:
        return repair_header(opts, cfg, sounders[0])
    sample_rate = opts.sample_rate
    if sample_rate is None and "driver=hackrf-htime" in opts.soapy.split(","):
        sample_rate = HTIME_RATE
    if opts.soapy and (sample_rate is not None or opts.center_frequency is not None):
        sounders = [dict(s, f0=s["cf"] - cfg["sample_rate"] / 2)
                    if not s.get("f0") and s["cf"] != "auto" else s for s in sounders]
    if sample_rate is not None:
        cfg["sample_rate"] = sample_rate
        cfg["if_rate"] = sample_rate / cfg["dec"]
    if opts.center_frequency is not None:
        sounders = [dict(s, cf=opts.center_frequency) for s in sounders]
    if opts.station_id:
        cfg["rx_station"] = dict(cfg.get("rx_station", {}), name=opts.station_id)
    if opts.soapy:
        try:
            return run_live(opts, cfg, sounders)
        except (RuntimeError, ValueError) as exc:
            print("  *** %s" % exc, file=sys.stderr)
            return 2
    use_hackrf = opts.hackrf or (opts.args or "").lower().startswith("hackrf")
    if use_hackrf:
        return run_hackrf(opts, cfg, sounders)
    return run_live(opts, cfg, sounders)


if __name__ == "__main__":
    sys.exit(main())
