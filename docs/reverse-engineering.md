# dsChirp reconstruction — verified findings

Facts here are **confirmed**, either by differential test against the original binary,
by cross-check with the `gr-juha` sources in `reference/`, or by parsing real captures.
Anything still inferred-but-unverified is marked TODO.

Target: Qt 5.15 + Qwt 6.1, Linux, exact behavioural clone.
Original build: Qt 5.9.1, Qwt 6, FFTW3 (double), GCC 5.4 / Ubuntu 16.04, non-PIE.

## How to verify

```
docker build -t dschirp-dev -f docker/Dockerfile docker
docker run --rm -v N:\ds_shirp_revers_eng:/work -v F:\MyData\ND\lfs:/data:ro \
    dschirp-dev bash /work/ionozond/tests/run_tests.sh
```

The original binary runs in the same container and is used as a reference oracle:

- `tools/oracle_getmedian.gdb` calls functions **inside the shipped binary** under gdb
  (it is not stripped and not PIE, so symbols resolve). Because there is no DWARF,
  calls must be cast: `set $f = (double (*)(double*, int*))getMedian`.
- `tests/run_oracle.sh` runs the whole GUI headless with fixture settings.

## Verified: `.lfs` file format

512-byte packed header, then a raw stream of `std::complex<float>` (interleaved
float32 I/Q) at `if_rate = sample_rate / dec`. Struct in `src/lfs_header.h`, taken from
`gr-juha/include/juha/lfs_header.h` and confirmed field-by-field against two real
80 MB captures (`test_lfs_header`: 31 offset assertions + parse).

`lfsheader_read` rejects anything whose `format_ver != 1.0f` or `header_size != 498`.
The newer `chirpsounder/lfs_header.py` writes `ver 1.1 / size 512`, so files from it are
**refused by this app**. Reproduced deliberately.

## Verified: spectrum pipeline

`QRxIonogram::readNewLfsSpecData` @0x46e6f0, reimplemented in `src/igmath.cpp` and
cross-checked against an independent NumPy implementation
(`python/spectrum_oracle.py`) on a real capture — agreement to **1.7e-13** relative,
i.e. FFT summation order only.

```
z[k]     = w[k] * (I[k] + j*Q[k])     periodic Hanning
S        = fft(z)                      batched, FFTW_FORWARD | FFTW_ESTIMATE
power[k] = re^2 + im^2
power    = fftshift(power)             half = (n+1)/2
power   /= getMedian(power)            noise-floor normalisation
power    = reverse(power)              delay axis flip
```

Frame-level: display floor is the **5th percentile** of all normalised power
(`nth_element` at `total * 5.0 / 100.0`); `maxDb = 10*log10(max)`; colour scale is
`setLevelInterval(0.125 * maxDb, maxDb)`.

## Quirks that must be preserved

These are all deviations from what a reimplementation would naturally write. Each is
reproduced on purpose.

1. **`getMedian` is not a median for odd n.** @0x471c80. It always computes
   `(max(lower half) + nth_element[n/2]) * 0.5` with no parity branch. Confirmed by
   calling the original under gdb: for `{5,1,9,3,7,2,8}` with n=7 it returns **4**,
   where a true median is 5. Spectrum lengths are powers of two so this never bites in
   practice, but it is reproduced exactly (`test_igmath`).

2. **Hanning window is periodic, divided by n not n-1.** @0x479a90.
   `w[k] = 0.5*(1 - cos(2*pi*k/n))`. This is *not* `numpy.hanning()`; it matches
   `scipy.signal.get_window('hann', n, fftbins=True)`. The step `2*pi/n` is narrowed to
   `float` before multiplying by `(float)k`, which is reproduced so the window matches
   bit for bit.

3. **`colormap_gradinet` — a live bug in the original, NOW FIXED.** Confirmed by xref:
   - `ParametersDialog::WriteSettings()` @0x457694 writes `colormap_gradient`
   - `ParametersDialog::ReadSettings()`  @0x458aee reads  `colormap_gradient`
   - `frmMain::getBaseSoundParams()`     @0x44f06e reads  `colormap_gradinet`  <-- typo

   So the checkbox round-trips correctly in the dialog, but the value frmMain puts into
   `QBaseSoundParams` (which drives the ionogram colour map) reads a key that is never
   written and therefore always falls back to its default. The user's gradient choice has
   no effect on the plots.

   **Fixed at the user's request**: `frmMain::getBaseSoundParams()` now reads
   `colormap_gradient`, so the checkbox takes effect. Marked `DSCHIRP_FIX_GRADIENT_TYPO`
   in `src/frmmain.cpp`, with the original behaviour recorded in the comment.

   **A second deliberate difference**, found when the generated config was first fed
   to a real host: `ParametersDialog` writes the "длительность импульса" field back
   verbatim, and `buildChirpConfig` emits every `[General]` key as `key = value`. When
   `tb` is absent or blank — as it is in any freshly created `config.ini` — the result
   is a bare `tb = `, which is a **Python syntax error**. The whole generated
   `chirp_config.py` then fails to import, so the sounder cannot start at all:

   ```
   ssas = 1
   tb =
   whiten = False
   ```

   Real deployments carried `tb = 0` (see `reference/gr-juha__apps__chirpsounder__chirp_config.py`),
   which is why the original never tripped over it. An empty `tb` now defaults to `0`,
   marked `DSCHIRP_FIX_EMPTY_TB` in `src/parametersdialog.cpp`, and `tb=0` was added to
   `tests/fixtures/config.ini` so the shipped default produces a file that parses.

4. **There are TWO colour-map settings, and they are different maps.**
   `IG_COLORMAP_LIST` is built at @0x41a075 by appending the map vectors in
   construction order (no reversal, unlike the QStringList combos):

       0 BLUE_BASE   1 WHITE_BASE   2 IG2      3 IG2_MOD   4 GRAY
       5 RAINBOW     6 RAINBOW_WHITEBASE       7 IG2_BASE  8 IG2_MOD_BASE

   `PDP_COLORS` is deliberately absent — it belongs to the power-delay-profile
   widget, not the selector.

   - `ig_colormap_index` (=1 as shipped) drives the **ionogram**
     → WHITE_BASE_COLORS, giving the white background of the manual's plots.
   - `colormap_index` (=8 as shipped) drives the **variation plots**
     → IG2_MOD_BASE_COLORS, whose bar runs magenta → blue → green → yellow →
     red, matching the colour bar in the manual's screenshots.

   Using `colormap_index` for the ionogram (which is what a casual reading
   suggests) gives visibly wrong colours.

5. **Combo-box lists are stored ascending, opposite to construction order.** The
   static initialisers build the QStrings descending then append them ascending:
   - `FFT_COUNT_LIST` = 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536
     → `fft_count_index=5` is **16384**, matching the manual.
   - `SAMPLE_RATE_LIST` = 3125, 6250, 12500, 25000
     → `sample_rate_index=3` is **25000**, matching `sample_rate=25000` in config.ini.
   - `IG_VERTICAL_SCALE_LIST` = "h, km", "t, ms"
     → `ig_vertical_scale_index=1` is **"t, ms"**, which is what the original's
     Parameters dialog showed for that setting.
   All three index cross-checks only work with this ordering.

## Derived products (SNR, LUF/MUF, PDP)

### calculateUsageFrequencies @0x478980

Finds the usable band by looking for a run of three consecutive spectra that
each contain at least three consecutive non-zero points (non-zero meaning
"survived the noise gate"):

- forward pass -> on the third qualifying spectrum, `lufIndex = s - 2`
- backward pass -> on the third qualifying spectrum, `mufIndex = s + 2`

Both indices start at -1, and the whole function is skipped when there are
fewer than three spectra or three points.

### calcAllSpecSnr @0x479d30

One SNR figure per spectrum, in dB:

```
noise = specMedianPower * 1.3862943611198906      // 2*ln(2)
sum   = total of every point > 0
snr   = 10*log10(sum/noise - 1)                   // only when the ratio >= 1
```

Spectra outside [lufIndex, mufIndex] get 0, as do spectra whose median is zero
or whose ratio falls below 1.

The sum must be taken over the **linear** normalised power, not the dB array:
each spectrum was divided by its own median in `buildSpectra`, so the median is
1 by construction and the noise estimate reduces to `2*ln(2)`.

### Frequency-band averaging

`getMinFreqBand()` @0x478bf0 returns `(freqMax - freqMin) * 1e6 / (specCount - 1)`,
the Hz covered by one spectrum. The "усреднение по частоте (кГц)" setting
averages the per-spectrum SNR over bands of that many spectra; a band narrower
than one spectrum has no effect.

### Power-delay profile

`getIntegratedPowerDelayProfile` @0x479350 is only a cached accessor; the work
is done in `calcShortAndIntegratedPowerDelayProfiles` @0x47ad60, now decoded
for the integrated half:

- power is summed across spectra for each delay row, but **only across spectra
  inside the usable band**, between `getLufIndex()` and `getMufIndex()` —
  frequencies outside the band contribute nothing
- each sample covers a delay interval **centred** on its row: the original
  takes `getValueY(i+1) - getValueY(i)` and halves it (the 0.5f @0x494478)

Both corrections were made after an initial inferred version that summed over
every spectrum and used left-aligned bins.

Still not decoded: the companion "short" profile, which uses a separate
`QShortPowerDelayProfileSample` type and is not needed by the ПЗМ panel.

### Second noise gate

`deleteObjectsUnderNoiseLevel(dst, src)` @0x478700 applies a statistical gate
after the Rosin one: for every spectrum that has any positive value, apply
`applyHardPowerLimitToSpec` at `specMedianPower * 2*ln(2)` — the same
1.3862943611198906 constant as `calcAllSpecSnr`.

**Unit caveat.** The threshold is a multiple of the median POWER, which implies
`QIonogramDataArray` holds linear normalised power rather than dB. This
reconstruction keeps its arrays in dB, so the caller passes the equivalent
level, `10*log10(2*ln 2) = 1.416 dB` for median-normalised spectra. That is
milder than the Rosin threshold, so this stage removes little on top of it —
which is consistent, but means it is not independently exercised.

**What 2·ln(2) is.** Not the median-to-mean conversion for an exponential it is
usually described as: that is 1/ln2 = 1.4427, since the median of an
exponential is `mean·ln2`. 2·ln2 = 1.3863 sits 3.9% below it (−0.17 dB), close
by the coincidence that 2·ln²2 = 0.961 rather than by derivation. For
exponential noise a threshold at `F · median` passes exactly `2^-F` of pure
noise, so this gate passes 38.3% of it — the quantitative reason it removes so
little. The value is the original's and is reproduced as such; only the
explanation was wrong.

## Verified: generated `chirp_config.py`

`frmMain::CreateConfigFile()` emits Python from the two `.ini` files. Rules recovered
from the disassembly and matched literal-for-literal against the real
`reference/gr-juha__apps__chirpsounder__chirp_config.py`:

- `true`/`false` → `True`/`False`
- `sample_rate` and `rate` are written in `NNNe3` form
- `if_rate` is emitted literally as `sample_rate/dec`
- string values are quoted (` = "`)
- `config_file` and `sound_app` are **skipped** — they are dsChirp's own settings and
  do not appear in the generated file (confirmed: the real file has neither)
- each active station becomes a dict inside `sounders = [ ... ]`; the receiver becomes
  `rx_station = {'name':..,'lat':..,'lon':..}`; the file ends with `get_all_sounders()`

## Axis geometry

Binary constants agree exactly with `reference/ionogr_clean__ig_utils1.py`:

- `freq_start = cf - sample_rate/2`, `freq_stop = freq_start + dur*rate`
  (7.5…32.5 MHz for cyprus1, matching the manual's screenshots)
- virtual range `= 3e8 * (±if_rate/2) / rate / 1e3` km → the `VIRT_HEIGHT_MIN/MAX`
  = ∓60000 constants found in `.rodata`
- `VIRT_HEIGHT_WINDOW_MARGIN_KM_DEFAULT = 180`, `VIRT_HEIGHT_WINDOW_KM_DEFAULT = 1500`
- ionogram window: `rmin = ray_distance(tx→rx) - 180`, `rmax = rmin + 1500 + 180`

`earthDistanceKmOriginal` in `src/common.cpp` matches
`reference/ionogr_clean__distance.py` line for line, down to
`EARTH_RADIUS_KM = 6378.137` and `LAY_E_SQR = 40000` (reflection at 100 km,
since `sqrt(d² + (2·100)²)`). The console uses `earthDistanceKm`, the correct
great circle on the same sphere, because the original's formula is short
wherever the stations are not on one meridian — see "The console's path
length was the original's, and wrong" below.

**Both are fed coordinates in the wrong units, and that is faithful to the
original.** The header's `lat`/`lon` are degrees and minutes as `DD.MM`, not
decimal degrees; every reader in the chain multiplies them by `pi/180` anyway.
Confirmed against a GPS fix taken at the receiving site with the site's own
GPSDO — 1.3 km from the `DD.MM` reading, 34.6 km from the decimal one — and
against the measured echo, whose leading edge sits +20.9 km above the `DD.MM`
ray distance versus +56.0 km above the decimal one. Full evidence in
[`lfs-format.md`](lfs-format.md). Not corrected here: it would move every
existing display, and the call belongs to the archive's owner.

## The HDF5 archive, so `.lfs` can be pruned

288 captures a day at 80 MB is **23.0 GB/day, 691 GB/month** — measured, not
estimated. The `.lfp` sidecar beside each is 70 kB and holds everything the
console displays, so the obvious move is to delete the capture. Two things stop
that: the console enumerates `*.lfs`, so a pruned capture silently vanishes from
the UI even though its sidecar is intact; and the sidecar is lossy and terminal,
holding only the *gated* dB array, so there is no re-tuning `obj_level`, no
switching to `--iono-mode snr`, and no reprocessing after a DSP fix.

`python/h5_archive.py` writes a third artifact: a windowed, median-normalised
power spectrogram in **chirpsounder2's `lfm_ionogram-*.h5` format**, 0–8000 km of
delay, **1.25 MB — 64× smaller than the capture**. Enable with `--h5` on
`lfp_products.py`, or `h5_archive = True` in the config for the sounder.

### Why that format reads without a line of new code

`ionograms-handler` already parses it (`muf/io_chirp.py`), and its loader
dispatches on the `lfm_ionogram-` filename prefix. The only non-obvious mapping
is `SNR`: `io_chirp.snr_to_power` returns `max(SNR + 1, 0)/NOISE_COEF`, and
`muf/spectro.py` computes the same quantity from a `.lfs` as
`row/(NOISE_COEF·median(row))`. Our `build_spectra` has already divided each
spectrum by its median, so **`SNR = normalised power − 1`** is the whole
conversion.

Verified against a real capture, loading the `.lfs` and the `.h5` through
`muf.loader` and comparing:

| | result |
|---|---|
| frequency axis | max difference 7 × 10⁻¹⁵ MHz |
| range axis | max difference **0 km** |
| power correlation | **0.9999999731** |
| median relative difference | 9.7 × 10⁻⁵ |
| cells within one float16 ulp | 88% |
| **MUF, all three extractors** | **identical to 0.000 MHz** |

Three conventions had to be right, and each was wrong first:

- **Frequency labels are bin centres, not starts.** A spectrum integrates
  `fft_count/if_rate` seconds; labelling it with the start put every column half
  a bin — 20.5 kHz — low.
- **The range step is `2·half_span/N`, not `/(N−1)`.** Bin *k* of an N-point FFT
  sits at exactly `k·sr/N`. `geometry()` uses `N−1`, treating the axis as
  symmetric and inclusive; over a 60000 km half-span the two differ by 3.7 km,
  half a delay bin. The archive uses the FFT's version. Correcting the console
  would move every stored `.lfp` axis, so that is left alone.
- **Light speed is 3e5, not 299792.458.** chirpsounder2 uses scipy's `c`, but
  `lfp_products.py`, `src/common.h` *and* ionograms-handler's own `.lfs` reader
  all use 3e5. Being exact here would put the archive's range axis 41 km from
  the sidecar's at the edge of the span — the same echo reading differently
  depending on which file you opened.

### What the threshold costs

chirpsounder2 NaNs out cells below `storage_snr_threshold` so deflate can
collapse the background. Measured on a real capture:

| threshold | file | vs `.lfs` | discards |
|---|---|---|---|
| none (our default) | 1.25 MB | 64× | nothing |
| 0.0 | 0.88 MB | 91× | `P < 1` — **half the cells** |
| 2.0 (their default) | 0.31 MB | 255× | `P < 3` |

`SNR = P − 1`, so a threshold of 0 is not the mild choice it looks: it drops
everything below the noise *median*, and `io_chirp` reads NaN back as a
constant. For an archive whose purpose is reprocessing, 0.37 MB is not worth
half the distribution.

### The echo window: the voltage the archive cannot hold

The archive is power, so once the capture is gone so is the fast part of the
channel: Doppler shift and spread, fading, the phase that carries group-delay
dispersion. `python/echo_window.py` keeps it. After dechirping, the echoes
occupy a beat band of a few hundred Hz out of the 40 kHz stored. The window
shifts that band to zero, low-passes it and decimates it, and appends it to the
archive as a root-level `echo_window` group: **1.57 MB** stored on cyprus1,
1/51 of the capture, lossless inside the band.

The format is ionograms-handler's `docs/echo-window.md`, version 1, and its
`muf/echo_window.py` is the reference. This writer is held to that reference,
not to itself:

- **The same window, but for the auto gate.** The union of `auto_gate` on
  the full-axis power ionogram and the 1–3 hop geometry, plus 150 km. It
  follows the energy rather than the path alone. `auto_gate` was ported line
  for line until issue 4, and now differs; see below.
- **The same samples.** The cut sums the taps one at a time in the order
  `scipy.signal.upfirdn` sums them, so it is bit-identical to muf's
  `resample_poly` at complex64. That matters because muf's verifier re-cuts
  with the stored taps and demands identical samples.
- **numpy and h5py only**, because scipy is optional on the station. The
  Kaiser taps come from the formula the specification writes out, and are
  stored, so no reader has to agree with this designer.

The sounder cuts the window into each archive it writes, unless
`echo_window = False` is set in the config. It reads the window back before
it lets the capture go. A window that fails holds the capture back. A
sounding with no echo and no usable path has nothing to keep, so it does not
hold the capture.

Measured 2026-10-16 against muf on the five 2026-02-04 cyprus1 captures,
03:00 to 18:00 UTC:

| | result |
|---|---|
| window, with muf given the header's coordinates | identical: 2486–4112 km, /45, 3595 taps, all five |
| stored samples against muf's | **0 of 222,304 differ**, all five |
| taps against `scipy.signal.firwin` | max difference 7 × 10⁻¹⁸ |
| muf's own `verify_window` on these files | passes: 82.6 dB stopband, 0.0006 dB ripple, re-cut identical, 0.000 dB power |
| sounder step, this PC | 1.9 s for the window, after 1.3 s for the products |
| archive | 1.25 → 2.81 MB a capture, +450 MB a station-day |

With its built-in station table, muf places cyprus1 0.6 km differently from the
header, so its own window is 0.6 km off this one. Both are valid. The
coordinates decide, not the implementation.

**The auto gate (issue 4).** muf's `auto_gate` counts the cells above each
row's 98% quantile and opens where that count peaks above 1.5 times its
median. Two things opened it far from any echo, and the union with the
geometry then spanned too much of the band to decimate, so the archive kept
all of it: 65 MB instead of 3, on 11 of 76 NIC1 soundings on 2026-10-21.

- *A chance peak.* On a flat noise-only band of 8,192 bins the count reaches
  1.5 times its median by chance: 1.54 at 07:10 on 2026-10-22, which held no
  echo.
- *The band edges.* A quantile threshold counts more cells wherever the floor
  is higher, and at night the boxcar decimator folds the outside band onto
  both edges (issue 3). At 19:20 on 2026-10-21 the edges stood 2.4 times above
  the centre and counted 39 against 5.6, and won over a real echo at 1,500 km.

This `auto_gate` counts a cell when it stands `DETECTION_DB` above the median
of the 64 bins around it in its row, which a rising floor cannot do and noise
alone practically never does, and opens only where three rows count within
40 km. Re-run on those two soundings, rebuilt from their stored voltage:

| sounding | before | after |
|---|---|---|
| 2026-10-21 19:20, echo at 1,465–1,523 km | gate at the band edge; whole band, 75.2 MB of window | gate 1,421–1,567 km; window 1,271–4,113 km, /27, 2.8 MB |
| 2026-10-22 07:10, no echo | gate at 57,000 km; whole band, 75.2 MB of window | no gate; geometry 2,487–4,113 km, /45, 1.7 MB |

Each gate takes 0.1 s on this PC.

The geometry alone would not do: issue 2's clock drift put that echo
1,000 km short of the path, outside the geometry gate.

The archives written before the fix are re-cut by `tools/recut_windows.py`. A
whole-band window is the capture mixed down by its shift and nothing else, so
the capture is rebuilt from it, checked by mixing it down again, cut by the
new gate, verified against the rebuild, and the archive replaced with its
time kept. A manual range, which is `save_raw_voltage` asking for the whole
band, is left alone. On copies of the two archives above: 65.5 → 3.6 MB and
66.0 → 2.7 MB, everything but the window byte-identical, about 9 s each.

**The full voltage.** `save_raw_voltage = true` widens the window to the whole
band: no shift, no decimation, one tap, which is a case the specification
already allows. The `.h5` then holds the capture sample for sample, and
replaces it outright. Measured 2026-10-16 on `cyprus1_20260204_120010`:

| | result |
|---|---|
| stored voltage against the `.lfs` samples | identical |
| size in the archive | 69.0 MB of 80.0, gzip with shuffle |
| sounder step, this PC | 2.3 s |
| muf's `verify_window` | passes: re-cut identical, 0.000 dB power |
| muf's ionogram from it at the stored 8192 window, against the `.lfs` | identical, 0.000000 dB |

It is the window's `z`, not chirpsounder2's root `z`, on purpose. muf takes a
root `z` to be v2's voltage, whose sample 0 is the sweep's 0 Hz crossing, and
would label every frequency of an ionozond capture 7.5 MHz low. The window
carries its own time and sweep frequency, so nothing has to guess.

At windows other than 8192, muf scales and interpolates the stored row noise
rather than recomputing it from the full band, so its ionograms there differ
from the `.lfs` ones by a median 0.10 dB, up to 5.4 dB at 4096. That
approximation is muf's, and a full-band window could do without it.

### Pruning: a floor and a ceiling, not an age

`tools/prune_lfs.py` deletes captures whose products exist. It deliberately
does **not** take a plain "delete older than N days", because age is not the
constraint — the disk is, and a fixed window either wastes space when the
archive is small or overruns when it is not, with the operator finding out
which only when a sounding fails for want of room.

Two numbers instead, deleting oldest first:

- `--keep-days` is a **floor**. Nothing newer is deleted whatever the disk
  looks like. This is the reprocessing window, since only the capture can be
  re-run at a different FFT length.
- `--free-gb` is a **ceiling**. Nothing is deleted at all while that much is
  already free; below it, pruning runs until the target is met and then stops.
  `0` prunes by age alone.

A capture is deleted only when its `.lfp` and `.h5` both exist, are newer than
it, and — for the archive — actually open with every required dataset and
matching axes. Existence is not enough: a file truncated by a power cut still
has a name and a size, and deleting 80 MB against it loses the sounding for
good. Verified on a fixture of three captures, where only the sound one was
selected:

```
kept:
  no .h5 archive                     1
  .h5 unreadable: ... truncated file 1
```

Dry-run by default; `--apply` deletes. `ionozond-prune.timer` runs it hourly
rather than daily — the check is cheap when there is nothing to do, and a disk
that fills between two daily runs costs a night of soundings.

The console had to change first. It enumerated `station_*.lfs`, so a pruned
capture simply stopped being listed — silently, since a file that is not
enumerated raises nothing. `CapturesIn()` now globs both extensions and dedupes
by stem, handing `QRxIonogram::load()` the `.lfs` name it expects; that function
already prefers the sidecar and never opens the capture when one is there.
`CaptureSettled()` skips the size-stability wait when there is no `.lfs` to
watch, which is correct rather than merely convenient: Python writes the sidecar
with `os.replace`, so it appears whole or not at all.

Verified end to end — after pruning, the capture still renders from its sidecar
and still yields MUF 25.338 / 25.379 / 25.420 MHz from ionograms-handler's three
extractors, identical to what the `.lfs` gave.

### The keep window has to fit the disk

Measured on the station: 117.5 GB total with 52 GB of it not captures, so about
65 GB is available to hold soundings. At 23 GB/day that is **under three days**,
and the seven-day default cannot be met at any free-space target — seven days is
161 GB. Nothing in the tool would have said so: `--keep-days` blocks deletion,
`--free-gb` asks for space, and the two can be quietly unsatisfiable, leaving an
hourly job reporting "still short of the target" as though something were
broken.

So the pruner now estimates the daily rate from the captures it finds and says
what the disk can actually hold, refusing to leave the arithmetic to the
operator:

```
rate    23.0 GB/day, so the disk holds about 2.0 days of captures
*** --keep-days 7.0 cannot be met here.
```

Workable settings for this station are `--keep-days 2 --free-gb 15`. The
archives are what make that tolerable: two days of raw captures is the
reprocessing window, while the `.h5` files behind them cost 0.36 GB/day and can
be kept indefinitely.

### What the archive still cannot do

Not a substitute for the capture in three respects, and pruning accepts all
three: `fft_count` is baked in at write time; the Rosin gate cannot be
re-derived, because `power_dynamic_limit` needs the *whole* spectrum and the
archive keeps only a window; and there is no complex time series, so no Doppler,
coherent integration or O/X separation.

### Which formats a sounding leaves behind

Three artifacts, and only one of them is a choice the operator should think
about for long:

| | size / sounding | 288 a day | who reads it |
|---|---|---|---|
| `.lfs` | 80 MB | 23.0 GB | our own reprocessing, nothing else |
| `.h5` | 1.25 MB | 0.36 GB | `ionograms-handler`, chirpsounder2 tooling, us |
| `.lfp` | 70 kB | 0.02 GB | the console, and only the console |

The defaults are **`.h5` on, `.lfs` off, `.lfp` always** — set in the parameters
dialog as `h5_archive` and `keep_lfs`, which reach the sounder through
`chirp_config.py` like every other `[General]` key.

`.lfp` is not offered as a checkbox on purpose. It is the only thing
`QRxIonogram::load()` opens, so a station that stopped writing it would run
perfectly and display nothing.

How long a capture survives is one number, `keep_lfs_hours`, because "keep"
and "keep for a while" are the same decision at different settings:

| dialog | effect |
|---|---|
| unchecked | deleted as soon as the archive verifies |
| checked, `без ограничения` (0) | kept indefinitely |
| checked, *N* hours | kept *N* hours, then deleted |

The window is swept **between soundings**, in the repetition period's idle
time, rather than on a timer — the setting the operator chose in the dialog is
the setting that acts, with no second place to look. `prune_lfs.py` remains for
the other axis, disk *pressure*, and both share `classify()`, so a capture the
dialog would keep and one the timer would keep are the same capture.

Sizing, which is the part hours do not make obvious: at rep=300 a retention
window costs **0.96 GB per hour** of it. The dialog's hint converts for you —
24 h is 23 GB standing, which on this station's 65 GB of usable space is about
the most that fits alongside anything else.

#### Two guards, both at the decision and not at the delete

Deleting the capture is the one irreversible act available here, so the
conditions are checked where the formats are decided, before a single sounding
has run:

1. **No archive writer, no deletion.** If `h5py` is missing the sounder turns
   `keep_lfs` back on and says so at startup. Losing a day to a full disk is
   recoverable; losing a day of captures to a missing package is not.
2. **No sidecar builder, no deletion** — same reasoning.

And at the delete itself, the archive is *re-opened and read back* before the
capture goes. Re-reading a file written seconds ago by this same process looks
redundant and is not: what is being checked is not that `write()` returned but
that the bytes reached the disk in a state another program can read. A full
filesystem, an interrupted flush or a half-written chunk all leave a file of
plausible size that `h5py` then refuses. Verified both ways against a
deliberately truncated archive — the capture is kept and the reason named.

The same `h5_archive.is_sound()` backs the pruner, so the immediate delete and
the hourly one cannot come to different conclusions about the same file.

#### float16 overflows on the direct signal

Found while testing this: the archive stores SNR as float16, which tops out at
65504, and one cell in 666730 of a real capture exceeds it and became `inf`.
The read path already mapped `+inf` to 65504, so nothing downstream was ever
wrong — but the write emitted a `RuntimeWarning` on **every** capture, which in
a sounder log is exactly the kind of noise that hides a real warning. Both
writers now clip before the cast. The affected cells are the transmitter's own
carrier at 48 dB above the noise median, not an echo.

### Off the station: NAS sync, and the launcher

Two conveniences that turned out to be one design question each.

#### `tools/nas_sync.py`

chirpsounder2 does have a sync, in `examples/sgo/backup*.sh`, and it is the
thing to compare against:

```bash
while true
do
    rsync -e "ssh -i ~/.ssh/id_rsa" -av --progress /data0/2* j@host:noire/iva/
done
```

Launched as a background child of the station's own launch script, so it lives
inside the receiver unit's control group rather than being a unit of its own
(`sgo_kuu_backup.sh` is the same with `sleep 120`; `backup_iva.sh` has no sleep
at all). The two scripts whose *names* suggest this job do something else
entirely: `sync_iono_data.py` HTTP-POSTs dashboard PNGs to a web server, and
`iono_housekeeping.py` deletes digital_rf ringbuffer scratch off a RAM disk.

Same transport, then, and **the explicit key is worth borrowing** — under
systemd there is no agent and no login shell to have loaded one, so naming it
is the difference between a sync that works unattended and one that works only
from a terminal. `BatchMode=yes` is ours and matters more: without it `ssh`
*prompts* for a passphrase or an unknown host key, and a prompt with no
terminal does not fail, it blocks. A timer whose last run never exited is a
sync that silently stops for ever.

The rest differs. Theirs pushes everything under `/data0` with `-av`, never
verifies, never deletes, and has no bandwidth limit; there is no `.h5` pruning
anywhere in chirpsounder2, so that half has no counterpart to copy. Here it is
one tool rather than two, because
uploading and pruning are one decision — a local `.h5` may be deleted exactly
when the NAS has a byte-identical copy, so the prune set is derived from the
verification rather than from a second age rule that would have to agree with
it by luck.

The verification is `rsync -n -c`, not size and mtime. Those agree for a file
truncated at a block boundary or written by a different run, and this is the
only check between a copy that exists and deleting the one that does not.
rsync itemises only what it *would* transfer, so **absent from the output
means present on the NAS** — parsed by `parse_itemized()`, which is a separate
function precisely so it could be tested without rsync, since getting it
backwards deletes files the NAS never received.

#### An unmounted mount point is an empty directory

The failure this guards against, met on the station before the sync ran in
anger: `mount_shares.sh` reported all four CIFS shares "already mounted" while
`cd` into any of them returned `ENODEV` and `findmnt -t cifs` listed nothing.

`/proc/self/mountinfo` gave the answer, and it was not the stale CIFS mount it
looked like:

```
47 32 0:36 / /mnt/ionozond_16tb rw,relatime shared:29 - autofs systemd-1 ...
```

**autofs**, from `x-systemd.automount` entries in `/etc/fstab` — triggers
standing in front of CIFS mounts that had never once succeeded (`dmesg`:
`cifs_mount failed w/return code = -113`, `EHOSTUNREACH`). `mountpoint -q`
sees the autofs and says "mounted", so the script skipped all four and did
nothing at all, while the real configuration lived in fstab where nobody was
looking.

An autofs trigger is the hardest case for a destination check: it answers
`stat()` happily, and it can list *empty without error* when the mount behind
it fails. Neither a device comparison nor a test listing catches it. Only the
mount table does, so `mount_entry_for()` reads `/proc/self/mountinfo`, finds
the longest mount point prefixing the destination, and refuses outright when
its type is `autofs`.

For the sync the consequence is worse than confusing. `/mnt/nas/ionozond` with
nothing mounted on it is indistinguishable from an empty directory by every
means that does not consult the mount table, and rsync would write a day of
archives onto the station's own root disk, silently, until the sounder stopped
for want of space.

So `local_dest_is_safe()` makes two tests, because each alone has a false
negative:

1. **not `autofs`, and not the root filesystem**, from `/proc/self/mountinfo`
   (falling back to an `st_dev` comparison where there is no mountinfo).
2. **the directory lists, under a 10 s alarm** — the session behind the mount
   is alive. A stale CIFS mount passes test 1, since the mount entry outlives
   the SMB session, and fails this one. The timeout is not decoration: I/O on
   a stale hard mount blocks rather than failing.

`--allow-local-disk` overrides both, for testing only.

`.lfp` is pruned like `.h5`, on the same window and the same proof, because it
is 20 MB a day of the same disk: by 2026-12-01 three months of sidecars came to
23.7 GB on 666 and helped fill the 110 GB the sounder records to. There is
deliberately no second setting for it — two windows would only drift apart, and
a sidecar without its archive is worth as little as the archive without it.

A `.lfs.partial` is the one thing deleted without proof. It is a capture the
sounder stopped writing, nothing derives a product from it, and `upload()`'s
exclude list never sends it anywhere; so age alone settles it, after a day,
whatever the retention window says.

Ordering against the other pruner: `NAS_KEEP_H5_DAYS` defaults to 30 and
`PRUNE_KEEP_DAYS` to 7, so captures go long before archives. Reversed, nothing
breaks — `prune_lfs.classify()` simply refuses to delete a capture whose `.h5`
is gone, which errs toward keeping data.

No credentials anywhere: SSH keys for a remote target, `/etc/fstab` with a
root-owned mode-600 credentials file for a CIFS mount. A password on the
command line is readable in `ps` by every user on the host.

Settings come from the parameters dialog (`nas_dest`, `nas_keep_h5_days`),
not from `/etc/default/ionozond`, and the unit deliberately does **not** pass
them as flags — a flag would outrank the dialog, and the dialog is where
anyone will look first. Precedence is `--dest` > the dialog > `$NAS_DEST`,
with the environment kept only as the fallback for a host with no console.
`NAS_BWLIMIT` stays in the defaults file, because it is a property of the
link rather than of the science.

`configwriter.cpp` has to quote `nas_dest` the way it quotes `data_dir`: an
unquoted path makes `chirp_config.py` a syntax error, and the symptom is a
sounder that will not start at all — a long way from the setting the operator
thought they were changing.

A station with no destination configured anywhere exits 0 with a line saying
so, rather than failing. An hourly timer that fails on a healthy host is how
an operator learns to ignore its failures.

`ExecCondition` skips the unit when `NAS_DEST` is empty, so a station with no
NAS does not mail a failure every hour. The form matters —
`test -n "${NAS_DEST}"` works because *systemd* expands the variable before
`sh` runs, while `${NAS_DEST:-}` would not: systemd does not implement that
syntax and would look for a variable literally named `NAS_DEST:-`.

#### The launcher

`tools/ionozond.desktop.in` plus `19-install-desktop.sh`, rendered into
`~/.local/share/applications` with the binary's absolute path — no sudo, since
a system-wide entry would point at one user's build directory anyway. Two
details cost time if missed: GNOME on 24.04 shows a *desktop* icon only when
the file is both executable and carries `metadata::trusted`, and the icon is
32×32 because that is all the original `.ico` ever held. Dropping a larger PNG
at the same path is the whole fix.

## The physics, and reading a trace

`docs/ionogram-physics.html` is the standing reference for how an ionogram is
formed: plasma frequency and the reflection condition, the secant law and why a
2634 km path reaches 30 MHz where a vertical sounder stops at 10, the group-path
formula with the multi-hop table computed for this circuit, the dechirp
identity, the resolution chain, and a lookup table from what an ionogram looks
like to which stage of the chain produced it.

Two results there are worth repeating here because they settle questions that
recur. Multi-hop delays on this path, at a virtual height of 300 km, are 9.01,
9.66 and 10.64 ms for one, two and three hops — which is where the parallel
traces in every good capture actually sit, so they are modes rather than
artifacts. And a genuine MUF cut-off always curves upward in delay before it
ends, because the ray is retarded as it approaches the critical frequency; a
trace that runs flat and stops at a hard vertical edge is an instrument fault.

Published for reading at
https://claude.ai/code/artifact/c1866682-7c7e-4395-922b-19ec77efb970

## Tuning ionogram quality

Three settings decide what an ionogram looks like. Measured on a real capture
(`cyprus1_20260204_000010.lfs`, whitened, 25 MS/s):

### The speckle filter — `obj_level`, `obj_size_horizontal`, `obj_size_vertical`

A point survives only if it has `obj_level` neighbours inside an
`obj_size_horizontal` x `obj_size_vertical` window. The original hard-coded
9 x 3 and 11; all three are now read from `config.ini` and settable in the
parameters dialog under **Очистка ионограммы**, because the right value depends
on the path and on the interference at a site.

| setting | surviving points | LUF | MUF |
|---|---|---|---|
| level 6 | 35099 | 7.66 | 32.34 |
| level 8 | 28604 | 7.66 | 32.21 |
| **level 11 (default)** | **14028** | **7.66** | **31.84** |
| level 14 | 4179 | **8.07** | **28.11** |
| window 9x5 | 33227 | 7.66 | 32.34 |

Lower keeps more of a faint trace and more noise; higher gives a sparser but
cleaner one.

**The LUF and MUF these produce are not measurements.** Measured over a whole
real day — all 288 captures of 2026-02-04, cyprus1 → yoshkar-ola — LUF is 7.66
and MUF is 32.34 in almost every one: the two ends of the 7.5–32.5 MHz sweep.
276 of 288 report MUF ≥ 32.0, and there is no diurnal variation whatsoever, on
a circuit where `ionograms-handler`'s own archive of the same path shows the
MUF swinging from ~11 MHz at night to ~32 by 06 UTC.

Profiling surviving points per spectrum shows why. On a 14:15 capture whose
visible trace ends near 20 MHz:

| band | surviving points per spectrum |
|---|---|
| 8.5–10.6 MHz | 25–28 |
| 12.6–20.8 MHz | **3–7** ← where the trace actually is |
| 22.9–31.1 MHz | 12–31 |

The trace is a *minority* of what survives the gate. `usage_frequencies` asks
only for three consecutive spectra each holding three consecutive non-zero
points, which residual interference at the band edges satisfies trivially — and
because the speckle filter clusters what it keeps, it satisfies it more easily
than random noise would. So the numbers describe the interference environment,
not the ionosphere. Changing `obj_level` changes which noise survives, not
where the trace ends: the 31.84 → 28.11 shift in the table above is noise
moving, not a MUF measurement responding.

The picture is trustworthy; the two numbers derived from it are not. A real
extractor has to require delay continuity across spectra — the trace is a
connected curve, and that is the property the current test ignores.

**The threshold has cliffs, not a gradient.** The filter counts surviving
neighbours, so a trace occupying `k` delay rows inside the window contributes at
most `obj_size_horizontal · k`. Counts on a clean trace are therefore quantised
to multiples of the window width — measured 9 and 18 for a 9 x 3 window at one
and two rows thick — and what `obj_level` really selects is **how thick a trace
has to be to survive at all**:

| obj_level (9 x 3) | trace must be | effect |
|---|---|---|
| ≤ 9 | 1 row | keeps everything, background stays noisy |
| 10–18 | 2 rows | the default 11 and 14 both live here |
| 19–27 | 3 rows | only the core of a strong trace |
| > 27 | impossible | deletes the whole ionogram |

Above `obj_size_horizontal` a one-row-thick trace is deleted outright however
strong it is. Between the cliffs the threshold only changes how much *noise*
clumping survives: measured on a synthetic ionogram at the 38% density the
statistical gate passes, a clean two-row trace survives 100% at every level from
6 to 14 while noise falls from 96.9% to 14.3%.

Real traces are not uniformly two rows thick, which is why the measured table
above shows level 14 keeping 4179 points against 11's 14028 — the thin parts go
first, and the SNR and usage-frequency panels, computed from what survives,
thin out with them. The dialog states the required thickness rather than a
fraction of the window, since the fraction is not what the filter tests. Note what the band edges do: at level 11 the LUF/MUF span nearly
the whole sweep, which means noise is still being counted as signal. Stricter
cleaning narrows it to something physically plausible — worth remembering that
LUF and MUF are only as good as the gate that feeds them.

### Whitening — `whiten`, `whiten_len`, `whiten_n`

`juha::whiten(nfft, navg)` ran ahead of the downconvert and the archive was
recorded with it on (`whiten=1, whiten_len=8192, whiten_n=30000`). Its
implementation is **not** in the backup — only a stock GNU Radio header with no
description — so `Whitener` in `tools/rx_dechirp.py` is a reconstruction from
the parameter names and `chirp_calc.py`'s one-line description of it as "the
amplitude domain adaptive filter before chirp downconversion".

Each FFT bin is divided by the running RMS of that bin, so a strong broadcast
carrier contributes one bin at unit amplitude instead of a spike the dechirp
smears across the delay axis. Measured against a synthetic echo at 8.9 ms with
four strong carriers added, scoring the echo against the worst other peak:

| | echo above the rest |
|---|---|
| unwhitened | 27.7 dB |
| nfft 4096, navg 300 | 22.4 dB |
| nfft 8192, navg 3000 | 31.2 dB |
| **nfft 8192, navg 30000 (the archive's)** | **33.4 dB** |

The echo's beat frequency was -890.0 Hz in every case, so the delay it reports
is untouched. Two things this measurement settled:

- **Small `navg` makes it worse than not whitening at all.** The gain estimate
  wobbles from chunk to chunk and amplitude-modulates the trace. The archive's
  30000 averages over roughly ten seconds, which is why it was chosen.
- **It needs scipy.** numpy promotes complex64 to complex128 for every
  transform: 77 MS/s against scipy's 140 on the same machine. `make_whitener`
  refuses to start without it rather than quietly dropping samples.

Cost is the real constraint, and it is what forced the pipeline. Measured on
the sounding laptop with both stages in one thread:

| | throughput | real time |
|---|---|---|
| dechirp alone | 56.3 MS/s | 2.25x |
| + whitening, 1 FFT thread | 19.6 MS/s | 0.78x |
| + whitening, 2 FFT threads | 22.6 MS/s | 0.90x |

Under 1.0x, so it could not run. But sharing a thread makes the two costs add
when they need not: solving `1/(1/22.6 - 1/56.3)` puts whitening alone at about
38 MS/s, and both stages clear 25 individually. `capture_one` now runs the
whitener in its own thread feeding a bounded queue, so the rate is the slower
stage rather than the sum — `min(38, 56)` instead of 23. The queue is bounded
because an unbounded one would grow until the machine swapped if the dechirp
fell behind, which is a worse failure than dropping the capture. Backpressure
runs the existing path: the whitener blocks on the queue, `full_q` backs up,
the receive loop waits for a free buffer.

One further quarter of the cost came off the power estimate. Profiled per
1 MS block, whitening spends 32% in the forward transform, 32% in the inverse,
12% in the divide and **25% computing the mean power** — and that quarter buys
precision the filter cannot use. With `navg = 30000` the running average spans
about ten seconds, so beta is near 0.004 and the variance of any single update
is suppressed regardless of whether 122 rows or 30 went into it. The estimate
now reads every `rows // 32`'th row. Scored on the same synthetic echo, all
rows and every 32nd both give 33.4 dB, and so does every 8th; only the cold
start still pays full price, once per capture, because nothing is smoothing it
yet. Note that beta still tracks rows *received*, not rows sampled — the filter
should follow the channel at the rate the channel arrives.

`--benchmark` reports both arrangements, and the pipelined line is the one that
decides. **Run it on the sounding host before enabling whitening** — it buys
nothing if the result is a capture with holes in it, and receiving still needs
a core of its own on top of the two.

The threaded path was checked against the serial one for bit-identical output;
both stages are stateful, so the single consumer draining the queue in order is
load-bearing, not incidental.

### FFT length — `fft_count`, in the parameters dialog

Already adjustable. It trades frequency resolution against delay resolution and
nothing else; there is no "better" setting, only a choice of which axis matters:

| fft_count | spectra | frequency step | delay bin | rows in the window |
|---|---|---|---|---|
| 8192 | 1220 | 20 kHz | 14.65 km | 117 |
| **16384 (default)** | **610** | **41 kHz** | **7.32 km** | **232** |
| 32768 | 305 | 82 kHz | 3.66 km | 460 |

16384 matches the sweep: at 100 kHz/s the transmitter moves 41 kHz during the
0.41 s each spectrum integrates, so the frequency step and the sweep rate agree.
Going coarser in one axis to gain the other is a real choice, but leaving it
matched is the reason the default is where it is.

### Per station — `fft_count`, `iono_pad`, `iono_overlap` in schedule.ini

The match above only holds at 100 kHz/s. At 500 kHz/s (Sodankylä, Magadan,
Norilsk) 16384 points make a 205 kHz × 1.5 km cell. That's too flat for a
trace whose delay drifts or spreads, and too wide for the 9 × 3 speckle filter,
which then spans 1.8 MHz of sweep. 4096 gives 51 kHz × 5.9 km, close to the
original's shape; `docs/ionogram-physics.html` has the derivation.

So a station group may carry its own `fft_count` (points), `iono_pad` and
`iono_overlap`. The schedule dialog shows them as three rows, plus a read-only
row with the cell size the FFT length gives at that station's rate.

- **Inheriting means the key is absent.** "общ." removes the key rather than
  writing 0. `buildChirpConfig` copies every key of a group into the station's
  dict, so a station without overrides produces byte-identical
  `chirp_config.py`, and the golden test still passes.
- **The sounder** (`rx_dechirp.product_grid`) builds each sidecar and `.h5` at
  the station's own values. Before this it never read `fft_count_index` at all:
  every sidecar was 16384, whatever the dialog said. Only the console's own
  fallback for a capture with no sidecar followed the dialog. Both now agree.
- **The console** gives each station's panels `base.forStation(tx)`, the
  dialog's parameters with that station's FFT length. A length not in
  `FFT_COUNT_LIST` is ignored.
- **Existing sidecars keep the grid they were built on.** To rebuild a
  station's archive at its new length, run:
  `lfp_products.py <dir> --fft 4096 --force`.

### The variation panels' period — `snr_period_hour`, `pdp_period_hour`

Setting the period to 24 h drew only the last two hours. The panels trim
correctly; they were never given more than two hours to trim. `LoadLatestCaptures`
capped the archive replay at a fixed 24 captures, and at the standard 300 s
repetition 24 captures *is* exactly two hours — the coincidence is why it looked
like a working setting rather than a hard limit.

The cap is now `periodHour * 3600 / rep` per station, ceilinged at 600. The
ceiling matters because a short repetition and a long period multiply: 24 h at
60 s would be 1440 files, and on an archive whose sidecars have not been built
each one costs 80 MB and 610 FFTs.

Replaying history also used to re-render every capture into the control panel on
the way past, since `addIg` promotes the previous ionogram each time. Only the
last two are ever displayed, so `addIg(file, keepControl)` now skips that for
everything before them — half the work on a 288-file replay.

### The console orphaned its sounder

`QProcess: Destroyed while process is still running`, repeated once per console
exit, naming `sounder.sh`. There is one `QProcess`, parented to the main window,
and `~frmMain()` did nothing but `delete ui` — so Qt destroyed it during
teardown without stopping the child. The shell died; python kept the radio and
kept writing `.lfs` files.

That matters more than a stray process. Start the console again and two
sounders compete for one N210, which presents as overflows appearing from
nowhere on a host with 2.2x of dechirp headroom — and by the entry below, one
overflow cuts the rest of the sounding. The `STOP` button always stopped it
properly; only closing the window did not.

`closeEvent` now asks (a clean stop lets the sweep finish, up to 250 s, which is
too long to block a window close on) and the destructor kills unconditionally as
a backstop. `tools/host-setup/15-check-orphans.sh` finds any left over from
before.

### Real-time priority: the group is not the gate

`error in pthread_setschedparam` at startup means UHD could not raise its
receive thread priority, which is the usual cause of sporadic overflows. The
obvious reading — the user is not in group `usrp` — is not the whole story.
What UHD needs is `RLIMIT_RTPRIO` above zero, and **pam_limits grants that when
the session starts**. Being added to the group afterwards changes nothing until
a new login, and `newgrp` does not re-run pam_limits on most distributions. So
`getent group usrp` can name the user while the running session still has
`ulimit -Hr` of 0.

The station is reached over a remote desktop, and logging out to pick up a group
can end the only way in. `su - $USER` looked like a way to get a fresh PAM
session from inside the existing one, but it is not: it wipes `XAUTHORITY`, so
the console cannot reach the display, and on this host it did not raise
`ulimit -Hr` either.

The limit is a per-process resource limit, inherited by children, and root can
raise it on a running process. So the reliable route needs no new session at
all:

```
sudo prlimit --pid $$ --rtprio=99
ulimit -Hr                          # want 99
$HOME/.cache/ionozond-build/ionozond &
```

The console inherits it, and so does the sounder the console spawns. It lasts
as long as that shell; a reboot makes pam_limits apply it everywhere
permanently, which is worth doing once the remote desktop is known to come back
on its own. The check script reports `ulimit -Hr` rather than only the group,
since the limit is what actually decides.

### "D" is not the dechirp being slow

UHD prints `D` on stderr for a sequence gap: datagrams the kernel or the NIC
dropped before UHD ever saw them. `O` and stall time mean the host could not
consume fast enough; `D` means the samples never arrived. They call for
opposite fixes, and the sounder's own log shows both.

A capture with real-time priority correctly in place still lost 184.1 ms across
2 overflows, with two `D` markers in the same window — so the CPU was never the
constraint. 25 MS/s of sc16 is 100 MB/s, four fifths of a gigabit link.

The startup line says which regime the link is in:

```
[INFO] [USRP2] Current recv frame size: 1472 bytes
```

1472 is 1500 minus IP and UDP headers, so the interface MTU is still 1500 and
**jumbo frames never took**, whatever `SET_MTU=9000` reported. At 1472 bytes,
100 MB/s is about 68000 packets per second; at 9000 it is under 12500. That
factor of five is the difference between a link with margin and one without.

Measured on the station, the counters name the culprit exactly:

```
rx_missed_errors: 5809541
RX ring: 256 of 4096 available
net.core.rmem_max = 50000000
```

`rx_missed_errors` counts frames the NIC had nowhere to put because the driver
had not drained the ring — loss *below* UHD entirely, which no CPU headroom or
socket buffer can touch. The ring was sitting at the driver default of 256 out
of a possible 4096. That is the cause, and `ethtool -G eno1 rx 4096` is the fix;
`12-host-tuning.sh` now does it, and installs
`/etc/NetworkManager/dispatcher.d/50-usrp-ring` to reapply it — ethtool settings
live in the driver rather than in any config file, so without that the ring
silently returns to 256 on the next boot and the loss returns with it.

Two things around it. `rmem_max` was 50 MB while the sounder asks UHD for
100 MB, and the kernel clamps silently, so the script now sets 100 MB.
And the MTU reads 9000 while UHD still reported `recv frame size: 1472` — its
probe fell back, and it has to be told: `--args recv_frame_size=8000`.

`open_radio` merges `recv_buff_size=100000000` and `num_recv_frames=4096` into
the device args unless the caller set them.

Raising the ring to 4096 halved the loss at a stroke — 2 overflows and 184.1 ms
became 1 and 78.3 ms — with `stalled 0.06 s` and 51% dechirp occupancy
confirming the host was never the constraint. The remaining loss is packet rate.
The ring buys time measured in packets, not bytes, so what it is worth depends
entirely on frame size:

| frame | packets/s at 100 MB/s | 4096-entry ring holds |
|---|---|---|
| 1472 B | ~68000 | 60 ms |
| 8000 B | ~12500 | 327 ms |

A 78 ms stall exhausts the first and not the second.

**But this link does not carry them.** Asked for 8000-byte frames, UHD reported
`Current recv frame size: 8000 bytes` and then every sounding died on its first
samples — 972, 973 and 1944 out of 6.125 billion — until the run guard stopped
the loop. UHD honours a `recv_frame_size` request without checking the far end
can honour it, so the agreement it reports is not evidence, and a host MTU of
9000 is not evidence either. Only a capture that completes is.

Jumbo frames are therefore **opt-in**, `JUMBO=<size>` on `sounder.sh`, not a
default derived from the MTU: the failure mode is total loss of service, which
is too high a price for an optimisation. `17-probe-frame-size.py` streams a
short burst at each candidate size and reports which actually deliver samples,
so the size can be chosen from evidence rather than from the MTU.

The report now also says *where* in the sweep the losses fell, because the
pattern names the cause. A capture with 17 gaps put all of them between 0 and
65 s of a 245 s sweep and none after — losses bunched at the start mean
something else on the machine is busy just after a sounding lands, the console
rendering the capture that just arrived being the obvious candidate. A link
that simply cannot hold the rate loses steadily throughout instead. `sounder.sh` therefore
looks up the MTU on the route to the radio and, when it is jumbo, asks UHD for
frames that size rather than accepting its fallback — `NO_JUMBO=1` disables it,
and `rx_dechirp` already recognises a stream that dies immediately as the
signature of a path that cannot carry the frames it agreed to.
`tools/host-setup/16-check-packet-loss.sh` reports the MTU, the ring, the drop
counters and the ceiling together; run it during a capture and watch whether
the counters move.

### An overflow cuts the ionogram dead, and why

An overflow does not merely lose signal for its duration. The samples after it
arrive with no marker, so the dechirp mixes them against a replica for the
wrong instant. The replica sweeps at `rate`, so losing `d` seconds of samples
moves every subsequent echo by exactly `d` in apparent delay. Measured on a
synthetic echo at 8.9 ms:

| samples lost | beat after the gap | apparent delay |
|---|---|---|
| none | −890.0 Hz | 8.90 ms |
| 1 ms | −790.1 Hz | −1.00 ms (−300 km) |
| 3 ms | −590.0 Hz | −3.00 ms (−900 km) |
| 40 ms | +3110.1 Hz | −40.00 ms (−12000 km) |

The delay window is only a few ms wide — 8 to 13.5 ms on the Cyprus circuit,
with the trace at 9 ms, so barely 1 ms of margin below it. **One overflow of
more than about a millisecond pushes the trace out of the window for the whole
remainder of the sounding**, which looks exactly like an ionogram sharply cut at
whatever frequency the sweep had reached. The cut frequency then varies from
capture to capture, because overflows happen at random times — 17 MHz in one
sounding and 30 MHz five minutes later, which is not a rate any ionosphere
moves at.

UHD timestamps every buffer, so the true sample index is knowable.
`capture_one` now compares each buffer's timestamp against the count fed so far
and pads any shortfall with zeros before the samples that follow it. Padding
rather than re-basing the phase keeps the whitener, the decimator and the file
length aligned; the lost stretch goes blank instead of taking the rest of the
sounding with it. Zero-filling restored −890.0 Hz exactly at every gap size
above. `--no-gap-fill` returns the old behaviour.

The filler blocks travel the same queue as real buffers, so the queue carries a
recycle flag: a filler is a throwaway array of its own size, and returning it
to the pool would hand the receive loop a buffer too small for the next `recv`.

### Browsing the archive from the control panel

The two ionogram panels only ever showed the newest capture and the one before
it, so looking at anything older meant rebuilding the console against a
different period. Everything needed was already there — the variation panels
are fed from the same files, one `addIg` call each — so the frame now keeps the
list it was being handed anyway and the control panel walks it.

Three buttons on the "Контрольная ионограмма" caption line: back, forward, and
return-to-following. The counter beside them reads `12/288`, with a filled
circle appended when the panel is pinned.

Two details that decide whether it is usable:

- **A pinned panel stops following.** New captures still land in the current
  panel and still feed the daily-course plots; only the control panel holds
  still. Without the pin marker that is indistinguishable from the sounder
  having stopped, which is why the counter says so rather than leaving it to be
  inferred.
- **Stepping onto the newest releases the pin** rather than parking one behind
  it. Otherwise the operator ends up following-but-not-following, with new
  captures apparently ignored and no way to tell why.

`m_history` holds paths only; rasters load on demand, so browsing a day costs
nothing until a panel is actually asked for.

### The ionogram drawn during reception

The original drew a sounding while it was recorded. `QRxIonogram`'s
`timerEvent` read whatever the sounder had appended (`readNewLfsSpecData`),
and the trace grew from the left across the 250 s. The port only loaded
finished captures, so the current panel showed the previous sounding until
the new one replaced it whole. It now draws live again
(`src/liveionogram.*`). The setting is "Строить ионограмму во время приёма"
(`live_ionogram`), on by default.

- **Found on disk, not through STATUS lines.** Every 2 s the console takes
  each station's newest capture that has no sidecar yet and was modified in
  the last 90 s. STATUS only reaches the console when it launched the sounder
  itself; the systemd service writes the same files.
- **Only new columns are computed.** Each tick reads the ~2 s just appended,
  from the page cache. At ×4/×2 that's about ten 65 536-point FFTs.
  `ScanForNewCaptures` still holds off while capturing; this doesn't, because
  it is a few milliseconds of work, not 80 MB and three panels. A newly opened
  console catches up 96 columns a tick.
- **It uses the sidecar's arithmetic.** That means the station's FFT length,
  zero-padding, overlap, gate or continuous mode, and speckle window. The
  sidecar that replaces the live picture therefore doesn't jump. Checked on
  the 2019 Cyprus capture at ×4/×2:
  - gated mode keeps the same 55 156 cells as `lfp_products.py`, max
    difference 6·10⁻⁶ dB;
  - continuous mode differs by at most 1·10⁻⁴ dB;
  - on the original grid it matches `loadLfsData` cell for cell.

  `tests/test_live.cpp` feeds a capture in uneven pieces and requires the
  grown picture to equal the one-pass picture bit for bit.
- **The speckle filter runs on a moving band.** New columns change the filter
  for half a window to their left. Re-running it from a full window back gives
  exactly the whole-array result, because the filter's edge clamp then falls
  where the whole array's does. The newest half-window stays empty until its
  neighbours arrive.
- **Hand-over.** When a sounding starts, the current panel's capture moves to
  the control panel, as `addIg` does for a finished one. The sounder's
  sidecar then replaces the live picture through the usual scan, with no
  second promotion.
  - An older sounding whose sidecar lands after the next one has started goes
    to the control panel, or only to the variation plots if the control panel
    is pinned.
  - A sounding stopped early is renamed `.partial`; the panels go back to how
    they were.
  - A following pop-out viewer draws it live too, keeping its zoom.
- **Captures the sounder hasn't finished are no longer loaded as finished.**
  Before, the scan could load a capture in the seconds between its last
  sample and its sidecar, computing it a second time beside the sounder.
  Opened mid-sounding, the console loaded half a capture and wrote a sidecar
  of it. Both waits now last up to 90 s for the sounder's sidecar.
- **`NIC4_*` no longer matches `NIC4_280_*`.** Captures are matched as
  `<station>_<yyyyMMdd>_<hhmmss>`, so one station's soundings stop appearing
  in another's panels.

### The console's path length was the original's, and wrong

`common.cpp`'s `earthDistanceKm` reproduced the original's great-circle
formula (from `ionogr_clean/distance.py`), whose second term lacks `cos Δλ`.
`lfp_products.earth_distance_km` had the correct one, while its docstring
claimed to match. The two agree on a shared meridian and nowhere else:

| Path | Original's formula | Correct |
|---|---|---|
| Cyprus | 2542 km | 2591 km |
| Magadan | 4414 km | 5476 km |
| Norilsk | 2741 km | 2447 km |

Sidecars, and so almost everything on screen, used the correct distance. The
console used the original's in two places:

- **The fallback.** A capture with no sidecar was drawn with its window
  0.2 ms off for Cyprus and 3.5 ms off for Magadan.
- **An empty panel's default axes.** The ПЗМ panel took its delay axis from
  these, and spread each sidecar's rows over that window. So the data were
  right but the labels were wrong: Magadan's read 14.1–19.7 ms for rows at
  17.7–23.3, and Norilsk's 8.6–14.2 for 7.6–13.2.

`earthDistanceKm` is now the correct great circle. The original's formula is
kept as `earthDistanceKmOriginal`, which `test_axes` uses to keep showing the
original's displayed window, alongside checks of the corrected one. The ПЗМ
panel now reads each column's delays from its own intervals and takes its
axis from the data, so it no longer depends on the console's geometry at all.

### ПЗМ is scaled to 16384-point spectra

ПЗМ sums the gated picture over the spectra between LUF and MUF, so its size
grows with how many spectra there are. Moving Magadan to 4096 points made its
columns four times larger, which rescaled the panel and washed out the rest
of the day. The console now weights each spectrum by its length relative to
16384 points (`analysisFftCount() / 16384`) as it hands ПЗМ to the panel.
Stations on 16384 read exactly as before. The sidecar keeps the raw sum, so
old and new sidecars are scaled alike.

### Checking the schedule and parameters before they cost data

`src/schedulecheck.*` covers mistakes that the console used to accept
silently. The schedule dialog shows the result live, below the table. On OK
it stops for any error, and for any warning this edit introduced; warnings
that were already present when the dialog opened don't stop it. The console
logs every issue at startup and after either dialog closes. The parameters
dialog has no list of its own, so the console pops up any new issue when it
closes. START asks before launching if there are errors.

**Collisions.** One radio follows one sweep. `rx_dechirp.py` takes whichever
station is due first: a tie goes to the first in `chirp_config.py`, which is
alphabetical. A chirp less than 3 s away counts as missed. The grid restarts
at each UTC midnight. A station that falls due while another station is
recording or building its sidecar is never recorded, and nothing reports it.
The checker replays that choice over a day:

- once with no processing time, which shows the sessions that are certainly
  lost;
- once with `2 + 0.06·dur` s of processing after each capture, which shows
  the sessions at risk. The 1.5 s measured for a 52 s capture is well inside
  this allowance.

Each lost session is blamed on the capture that held the radio. Where it
helps, the checker gives the longest `dur` for that station that spares the
victim. It re-simulates that `dur` before suggesting it. It never suggests
moving `chirpt`, because the transmitter sets that. The same replay catches a
station against itself: if `dur + 3 > rep`, every other session is lost.

**Values `chirp_config.py` cannot carry.** `configwriter` copies values in
verbatim, so each must be a Python literal exactly as typed. Each of these is
an error:

- `56,38` is a syntax error inside the dict;
- `0300` is a syntax error in Python 3;
- a quote in a station name breaks `'name':'…'`.

A Cyrillic name is accepted, but `pack_lfs_header` encodes it as Latin-1, and
the capture fails. `rep ≤ 0` hangs `determine_next` in an endless loop.

**Settings that are legal but lose data:**

| Setting | Result |
|---|---|
| `dur·rate` wider than the sample rate | The rest is noise outside the band. Magadan and Norilsk at 52 s × 500 kHz/s are 2 s over; 50 s is enough. Overshoot under 0.5 s is ignored, which covers Sodankylä's 500.0084. |
| Delay window past ±if_rate/2 at the station's rate | The window folds over. This is an error. |
| FFT longer than the capture, or too few spectra for the 9-wide speckle filter | No ionogram, or an empty one. |
| `obj_level` above the filter window's cell count | `deleteSmallObjects` removes everything. |
| `chirpt` outside 0…rep, or `rep` not dividing 86400 | The sounder and the console's session panel disagree about when sessions happen. |
| `sample_rate` disagrees with `sample_rate_index` | The two copies in `config.ini` give different values. |
| Coordinates 0, 0 or out of range | The delay window is drawn in the wrong place. |
| `cf` below 1 MHz or a sweep under 1 MHz | The value was probably entered in the wrong units. |
| `data_dir` missing or not writable, `sound_app` missing | Nothing is recorded, or nothing is started. |
| Free disk under the sounder's 5 GB floor plus one capture, or kept `.lfs` outgrowing the disk | The sounder skips sessions. |

The checker suggests a shorter capture only when the shortened sweep still
covers 5 MHz. Cutting Magadan's 52 s sweep to 6 s so that NIC_900 fits in
would be no answer. The checker also tries recording the blocking station
every other session: it doubles that station's period and keeps whichever of
the two grids frees the victim. With Magadan every 5 min at :x0:00, NIC_900
at 5:15 lands inside Magadan's 5:00 capture every time. Recording Magadan
every 600 s at chirptime 0 frees NIC_900.

Advice, not faults: when the cell is 4× or more from the original's
41 kHz × 7.3 km, the checker names the FFT length that restores it. That
length is 16384·(100 kHz/s ÷ rate)·(if_rate ÷ 40 kHz), rounded to a power of
two. At 500 kHz/s this gives 4096.

### chirptime is when the sweep reaches the band edge

The sounder starts its reference sweep at `cf − sample_rate/2` at
`chirptime`, so `chirptime` is the moment the transmitter passes that
frequency. It is not the moment the transmitter passes 0 Hz. At 500 kHz/s,
an error of 1 s puts the signal 500 kHz away from a band only ±20 kHz wide,
and nothing is recorded at all.

The ISZF receiver at Tory gives the real parameters for its transmitters, all
at 500000 Hz/s, sweeping 4 → 30 MHz in 52 s, every 300 s, with a transmitter
delay of 0:

| Transmitter | Starts at 4 MHz at | Schedule here |
|---|---|---|
| Magadan | :x0:00 and :x5:00 | cf 16500, chirptime 0, rep 300 |
| Norilsk | :x3:00 and :x8:00 (offset 3 min 0 s) | cf 16500, chirptime 180, rep 300 |

For both, `dur` is 50: the band covers only 4–29 MHz. Tory's "Задержка" of
9 and 6 ms is only where its delay window starts on its own paths.

The earlier values of 8 and 188 assumed the sweep passes 0 Hz at the slot
time, which made every capture 8 s late. Even with the timing right, neither
station is heard at Yoshkar-Ola. Both transmit antennas point at Irkutsk:
Magadan's rhombic at 274°, where Yoshkar-Ola lies at 315°. ISZF confirmed
that the antenna faces away.

### Station panels scroll and stretch

The original stacked the stations in a splitter. The splitter's minimum
height is the sum of its panels' minimums, about 390 px each. A third station
therefore pushed the window past the bottom of a 1080-line screen, cutting
off the last panel and the log pane. Even with fewer stations, a panel could
only be made taller by making its neighbour shorter.

`StationStack` replaces the splitter and sits inside a scroll area:

- **Grip:** each panel has a grip along its bottom edge. Dragging it sets
  that panel's height, and the panels below move down.
- **Height:** a panel nobody has resized shares the visible height, as
  before. A resized panel keeps its height. Double-clicking the grip resets
  it.
- **Scroll bar:** it appears only when the panels don't fit.
- **Saving:** heights are saved as `StationHeight/<station>` in `config.ini`.
  That is outside `[General]`, so they never reach `chirp_config.py`.

The four plots in a panel are also laid out tighter:

- The capture time has moved from a bold title above each ionogram into its
  caption row. It is shown in UTC and in Moscow time, as in
  `10 окт. 10:35:00 UTC (13:35:00 МСК)`. Moscow time has been UTC+3 all year
  since 2014; its date is shown only when it differs from the UTC date. A
  long caption is cut off in a narrow window rather than forcing the window
  wider.
- The colour bars stay on all four plots.
- The top row's x-axis titles are gone. The plot below repeats the same axis
  and keeps its title.
- Qwt's canvas margin, scale gaps and 2 px sunken frame are trimmed.

At the same panel height, the ionogram canvases are about 25 % taller
(108 → 134 px at two stations on 1080 lines). The pop-out viewer keeps its
title and margins.

### What the console is for, once the service runs

The division is not obvious, because the console looks like the thing that
sounds and mostly is not:

- **It writes the sounder's configuration.** Accepting the parameters or
  schedule dialog regenerates `chirp_config.py`, which is the only thing the
  service reads. Without the console having been through those dialogs at least
  once, the service has no configuration and fails on start. This is the part
  that cannot be skipped.
- **It displays the archive.** Ionograms, the two daily-course panels, disk and
  CPU. Entirely passive — it reads `.lfs` and `.lfp` files and never touches the
  radio, so it can be open while the service sounds.
- **Its START button is the manual alternative to the service**, and only usable
  when the service is stopped. One process holds the radio; `sounder.sh` refuses
  to start a second and says which of the two ways forward to take.

The trap this creates: a change accepted in a dialog rewrites `chirp_config.py`,
but a sounder already running has read the old one. The console warned about
that only for its *own* sounder, through `m_running` — which is false when the
service holds the radio, so the operator saw the panels rebuild, concluded the
change had taken, and the station carried on with the previous settings
indefinitely. `RebuildStations` now checks `systemctl is-active` as well and
names the restart command.

### The console and the service were not the same configuration

`sounder.sh` read `JUMBO` and `RADIO_ADDR` from its environment only. The
systemd unit supplies them through `EnvironmentFile=`; nothing supplied them to
the console, so pressing START ran the same script in a materially different
configuration — UHD fell back to 1472-byte frames, five times the packet rate,
which is exactly the overflow storm the tuning exists to prevent. The two logs
differ by one INFO line:

```
[INFO] [USRP2] Current recv frame size: 1472 bytes     <- console
[INFO] [USRP2] Current recv frame size: 4000 bytes     <- service
```

`sounder.sh` now reads `/etc/default/ionozond` itself, with anything already in
the environment winning, so the service's values and a one-off
`JUMBO=8000 sounder.sh …` both still override it. Routing both paths through
one script was supposed to guarantee they behaved alike; it only guaranteed
they ran the same code.

Watch for the other half of the same failure: `The recv buffer could not be
resized sufficiently. Actual sock buff size: 50000000` means `rmem_max` has
reverted to its default — the sysctl file survives a reboot but a manual
`sysctl -w` does not, and neither does `ethtool -G`. Re-run `12-host-tuning.sh`.

### A wedged receiver, not a bad sounding

The failure that killed the station overnight was not gradual. One capture
stalls badly — 135 overflows, 27 s of samples lost, the receiver stalled 45 s
of 280 — and then *every* capture after it returns
`rx_metadata_error_code.timeout` with zero samples, until the guard stops after
three. Draining between captures does not clear it, because what is wedged is
the stream rather than the socket.

`Radio.reset_stream()` throws the streamer away and builds a new one, and the
failure path calls it before each retry. That is far cheaper than re-opening
the device, which would mean re-disciplining the clock from GPS and losing the
schedule. **Whether it clears this particular wedge is unverified** — it could
not be tested without provoking the fault on the radio — so the guard stays
behind it, and its message now says the reset was already tried.

### Zero-filled gaps can make a whole spectrum zero

`build_spectra` divides each spectrum by its own median. Once overflow gaps are
zero-filled, losing more than one FFT window in a row makes a spectrum entirely
zeros, whose median is zero: the divide became 0/0 and put NaN across that
column, which propagated into the gate, the SNR sum and the sidecar. Visible as
`RuntimeWarning: invalid value encountered in divide` in the sounder's output.
Such a spectrum is now left as zeros, which is what it is.

### White stripes in the daily-course panels

The Сигнал/шум and ПЗМ panels are built one column per capture, so anything
that costs a capture leaves a white column. Reading the striping is the fastest
way to tell what a night went wrong, because the *shape* of the white separates
the causes:

| Stripe | Meaning |
|---|---|
| Full height, one column | A sounding produced no usable file. `.partial` from a failed capture, or the run guard having stopped the loop. |
| Full height, several adjacent columns | The loop stopped and was restarted — the guard gives up after three empty soundings, so a block of them is the signature. |
| Upper part only, ragged lower edge | The capture completed but the trace was cut. Everything above the cut frequency has no signal to report, so the SNR column ends where the trace did. |
| Speckled white through the body | Gate too strict: individual spectra with nothing surviving. Not a capture problem. |

The whole-day view from 30 August makes the point. Dense striping up to about
17:30 and none after: the fixes described above — receive ring, `rmem_max`,
4000-byte frames — landed in that hour, and every capture since has been clean.
Before them the ragged upper edges were overflow cutting the trace mid-sweep,
and the full-height columns were the guard stopping a loop that had produced
three empty soundings in a row.

So the daily-course panels are a fault log as well as a propagation record.
A day of continuous colour is the evidence that the receive path is healthy;
that is worth more than any single ionogram looking good.

### The station, once it worked

Twelve clean captures in a row, zero overflows, after three independent fixes:
the NIC receive ring raised from 256 to 4096, `rmem_max` from 50 to 100 MB, and
4000-byte frames — which the link carries although 8000 killed it outright.
Occupancy settled at 47–54% of the clock with 0.03–0.05 s of receiver stall, so
the host has roughly twice the margin it needs.

One thing the clean runs exposed. Every capture reported `overflows 0` beside
`1959 gaps`, and the numbers were **identical every time** — 5838 samples in
1959 gaps, 2.98 samples each. Deterministic repetition is not packet loss.

UHD returns the buffer timestamp as a double, and at Unix-epoch magnitude one
ulp is already 6.0 samples at 25 MS/s, so `expected − fed` rattles by a couple
of samples on every buffer and the fill logic dutifully inserted them. Not
harmless: the insertions accumulate, drifting the trace **70 km — about ten
delay bins — by the end of the sweep**.

Gaps below 1024 samples are therefore no longer filled. That is 172× the
timestamp's own precision and still under two delay bins, so nothing real is
suppressed and nothing spurious inserted. The suppressed jitter is reported
rather than hidden, since a rise in it would mean the clocks really are
diverging rather than merely rounding.

### Borrowed from ionograms-handler — the continuous ionogram

`ionograms-handler` renders an ionogram very differently, and the difference is
most of why its output reads as sharper off a comparable receiver. Its numbers
only mean anything together (`muf/spectro.py`, `muf/render.py`):

```python
NOISE_COEF = 4 * math.log(2)                      # spectro.py:31
floor = NOISE_COEF * np.median(spectrum)          # spectro.py:189, full spectrum
out[i] = row / floor                              # spectro.py:191, divide only
...
return 10.0 * np.log10(np.maximum(power, floor) / floor)   # to_db, floor=1e-3
...
DEFAULT_CMAP = "jet"; DEFAULT_VMIN_DB = 20.0; DEFAULT_VMAX_DB = 75.0
```

Referencing the log to `1e-3` rather than to 1 puts 0 dB thirty decibels below
unity, so the equalised noise floor lands near 26 dB — measured 26.1 on a
synthetic capture — and a window starting at 20 keeps a few dB of floor
visible. That is why the background reads as textured dark blue rather than
flat. Four things worth taking:

1. **Nothing is deleted.** They plot the continuous field and let the eye do
   the gating. Ours thresholds each spectrum, despeckles, and stores zeros for
   the rest — measured on the same synthetic capture, **the gate keeps 5.4% of
   the array and zeros the other 94.6%**. Multi-hop traces and the
   ordinary/extraordinary split live in exactly that discarded structure.
2. **A fixed colour window** rather than scaling to the peak. On a continuous
   image the peak is the direct signal and the structure worth seeing sits tens
   of dB below it.
3. **The log reference**, which is what makes 20 and 75 absolute numbers that
   mean the same thing in every capture instead of per-image percentages.
4. **jet**, added as `ig_colormap_index` 9.

`compute(..., iono_mode=...)` takes `"gated"` (the original, still the default)
or `"snr"`. **LUF, MUF, SNR and PDP are derived from the gated array in both
modes** — verified identical, 7.67 / 9.83 MHz either way — so switching changes
what is displayed and nothing that is measured.

Note the noise coefficient is theirs, not ours: `NOISE_FACTOR` here is 2·ln2 =
1.3863 and theirs is 4·ln2 = 2.7726, both commented as converting the median of
an exponential to its mean. That conversion is 1/ln2 = 1.4427, since the median
of an exponential is `mean·ln2`. Ours is 3.9% below it (−0.17 dB) — close by
coincidence, because 2·ln²2 = 0.961 — and theirs is exactly 2× ours, +2.84 dB
above the correct value.

Where the constant multiplies the median to form a **threshold**, the fraction
of pure-noise cells that survive is exactly `2^-F`:

| F | value | dB above median | noise cells passing |
|---|---|---|---|
| 2·ln2 (ours) | 1.3863 | 1.42 | 38.3% |
| 1/ln2 (median→mean) | 1.4427 | 1.59 | 36.8% (= 1/e) |
| 4·ln2 (theirs) | 2.7726 | 4.43 | 14.6% |

Which is right depends on the job. As a *divisor* — their use — it only sets
where the colour window sits, and theirs is calibrated against it, so
reproducing their scale means keeping 4·ln2. As a *threshold* — our use, in the
second gate — 2·ln2 passes 38% of noise, which is why the Rosin threshold and
the speckle filter have to do the real work downstream.

The `.lfp` header gained `min_value_db` at 0x120 and the mode flag at 0x124,
which were unused padding. Sidecars written before this read back as 0.0 and
gated, which is the old behaviour exactly. `RasterData` gained `setPowerMin`
because its Z interval started at a hard-coded 0.0.

### Sidecars must be rebuilt

The console reads the `.lfp` in preference to the capture, so changing any of
this leaves old ionograms rendered the old way until their sidecars are
regenerated:

```bash
python3 python/lfp_products.py ~/ionograms --recurse --force --obj-level 14
```

## Structural deviation from the original

The numeric kernel lives in `src/igmath.{h,cpp}` rather than inline in `QRxIonogram`
and `QIonogram`, so it can be tested without linking Qt/Qwt. Behaviour is identical;
only the placement differs. Everything else follows the original's translation-unit
layout, recovered from the `_GLOBAL__sub_I_<file>.cpp` symbols.


## Verified: ionogram rendering

`tools/render_ionogram.cpp` runs the whole chain headless and writes a PNG
(`tools/render.sh` builds and invokes it). On `cyprus1_20191023_071510.lfs` it
produces a recognisable oblique ionogram: two traces at ~8.9-9.1 ms spanning
~9 to ~19 MHz with the usual nose near the MUF and a 35.7 dB peak at
18.95 MHz — matching the ionograms in the user manual.

### Row order: why the original reverses the spectrum

The delay-axis orientation is easy to get backwards and nothing in the
disassembly states it outright. Settled empirically by profiling mean power per
row (`RENDER_PROFILE=1`): the returned signal sits at rows 8554..8575.

- rows ASCEND with delay → that band is +2655..+2809 km, just beyond the
  2599 km ray path. Correct.
- rows DESCEND with delay → the same band is −2684 km. Unphysical.

The physical reason: dechirping against a local replica running ahead of the
received sweep drives the beat frequency negative as echo delay grows, so after
`fftshift` the rows run long-delay-first. The `reverse` in
`readNewLfsSpecData` puts them back into ascending-delay order. It is not
cosmetic and must not be dropped.

### Noise gate

`QIonogram::getPowerDynamicLimit` @0x477a90 is a **Rosin (triangle)
threshold**, reconstructed in `igmath.cpp`:

1. bin the dB values into integer bins, negatives folded into bin 0
2. convert the histogram to a survival curve S(d) = count of points >= d
3. return the d maximising `N - (N/limit)*d - S(d)` — the bin where the curve
   falls furthest below the chord from (0,N) to (limit,0)

`applyHardPowerLimitToSpec` @0x478520 then zeroes everything strictly below it.

The threshold must be computed over the **whole** spectrum, not the cropped
delay window: 231 windowed rows do not sample the noise distribution well
enough and the threshold comes out near zero.

### Colour scale caveat

Scaling colours to the frame-wide maximum (what
`setLevelInterval(0.125*maxDb, maxDb)` implies) flattens the display whenever
the direct signal falls outside the delay window — the visible band then
occupies the bottom sixth of the scale and reads as pure noise. The original
avoids this through `QIonogram` post-processing that is not yet implemented
(`applyPowerLimit`, `deleteObjectsUnderNoiseLevel`, direct-signal cutting).
The render tool scales to the window maximum for now; `RENDER_GLOBAL_SCALE=1`
restores the frame-wide behaviour for comparison.

## Status

| Component | State | Verified against |
|---|---|---|
| `src/lfs_header.*` | done | 31 offset assertions + 2 real 80 MB captures |
| `src/igmath.*` | done | original binary via gdb, + independent NumPy |
| `src/configwriter.*` | done | **byte-identical** to the original's output |
| `src/schedule.*` | done | original's session panel + real capture filenames |
| `src/common.*` | done | combo lists confirmed in the original's dialog |
| `src/frmmain.*` + `frmmain.ui` | shell builds and runs | screenshot vs original |
| `src/qigcolormap.*` (10 maps, 33 colours) | done | extracted from `.rodata` |
| ionogram raster pipeline | done | renders a real trace from a real capture |
| `src/rasterdata.*` | done | index mapping taken from @0x472380 |
| `src/qrxionogram.*` (Qwt plot) | done | renders a real capture, axes match |
| `src/qigframe.*` (2x2 panel group) | done | layout matches the original |
| `src/parametersdialog.*` | done | screenshot vs the original's dialog |
| `src/scheduledialog.*` | done | screenshot vs the manual |
| `QSessionInfoWidget` / `QCpuUsageWidget` / `QDrivePieChart` | done | screenshot vs original |
| `src/snrvariationswidget.*` | done | renders from real captures |
| `src/pdpvariationswidget.*` | done | renders from real captures |
| `src/datetimescaledraw.*` | done | formats recovered from `.rodata` |
| `getPowerDynamicLimit` + `applyHardPowerLimitToSpec` | done | unit tests |
| `calculateUsageFrequencies` (LUF/MUF) | done | decoded from @0x478980 |
| `calcAllSpecSnr` | done | decoded from @0x479d30 |
| SNR frequency-band averaging | done | `getMinFreqBand` @0x478bf0 |
| integrated power-delay profile | done | decoded from @0x47ad60 |
| `deleteObjectsUnderNoiseLevel` | done | decoded from @0x478700 |
| remaining QIonogram analytics (~17 methods) | not started | |
| deployment docs (modern + 16.04) | done | see `DEPLOY.md` |
| `.lfp` sidecar format + reader/writer | done | round-trip test + Python cross-read |
| `lfp_build` archive tool | done | 747x on real captures |
| GUI harness (noVNC, 4 modes) | done | see `gui/README.md` |

Resources were extracted straight out of the binary's Qt resource bundle
(`analysis/extract_qrc.py`): the four PNG icons, the app `.ico`, and the factory
default `config.ini` / `schedule.ini` are the originals, not recreations.

### One more original quirk

The shipped factory `config.ini` (`res/ini/config.ini`, extracted from the binary)
writes `sound_app_dir=...`, but every code path reads and writes `sound_app`. On a
genuinely fresh install the sounder path therefore starts out empty and has to be set
in the Parameters dialog before a session can run. Left as-is.

### Driving the original

`tests/drive_oracle.sh` runs the shipped binary under Xvfb and clicks through it with
xdotool. Two things are needed to get it as far as generating a config:

- Cyrillic fonts must be installed or the whole UI renders as `?` boxes.
- `ParametersDialog` refuses to accept unless the configured `config_file` path
  already exists, so the fixture pre-creates it. Until the dialog has been accepted
  once, `frmMain`'s copy of the filename is empty and Start silently does nothing --
  the filename only reaches frmMain through the `changeConfigFileName` signal.


## New: the .lfp derived-products sidecar

Not part of the reconstruction — a forward step agreed with the user. Spec in
`docs/lfp-format.md`, C++ in `src/lfpfile.*`, Python reader in `python/lfp.py`,
archive tool in `tools/lfp_build.cpp`.

Measured on real captures: **76.3 MB -> 108 kB, a 747x reduction**, ~330 ms per
capture to build. The viewer now prefers the sidecar and writes one when it is
missing, so a capture costs 80 MB and 610 FFTs exactly once.

Three `.lfs` mistakes are deliberately not repeated:

1. the version is two `uint16`s with a stated compatibility rule, not a `float`
   compared for exact equality
2. `header_size` always means the whole header, with one writer definition
3. every parameter that changes the output is stored in the file

`lfs_list()` in the operator's own scripts filters on `.endswith(".lfs")`, and
`ig_cleaning.py` writes its PNGs to a separate destination directory, so a
`.lfp` beside each capture does not disturb the existing tooling.

### Open issue: LUF/MUF are near-useless on gated-but-uncleaned data

On a real capture the decoded `calculateUsageFrequencies` returns
LUF 7.5 MHz / MUF 32.25 MHz — essentially the whole sweep. That is the
algorithm behaving as decoded: the run-detector only needs three consecutive
spectra with three consecutive non-zero points, and gated noise still leaves
scattered points across the whole band.

This is the reason the un-implemented cleaning stages matter. `deleteSmallObjects`,
`fillMask` and `medianEqualize` exist precisely to remove that speckle, and
until they are implemented the band edges, the SNR band gating and the PDP's
luf..muf restriction are all effectively inert. Worth doing before trusting any
of the three.
