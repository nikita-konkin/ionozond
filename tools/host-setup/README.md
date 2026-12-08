# host-setup

Bringing up a sounder host — network, USRP, drivers — on a machine you can only
reach remotely.

Written for **Ubuntu 24.04 with NetworkManager**. Every script here is either
read-only or arms its own rollback before it changes anything.

## The rule

The remote session rides on one interface. Almost every lockout is the same
failure: a new interface takes the **default route**, traffic reroutes through
a network that cannot reach the outside, and the session dies.

Neither wired interface needs a default route:

| interface | purpose | needs a default route? |
|---|---|---|
| WiFi | internet, remote session | **yes — leave it alone** |
| onboard Ethernet | direct link to the USRP | no, it is point-to-point |
| USB Ethernet | corporate LAN, storage | no, only a route to that subnet |

So: **WiFi stays the only default route.** Both wired profiles are created with
`ipv4.never-default yes`, which makes it impossible for them to install one
regardless of what the other end advertises.

The scripts also never touch the existing WiFi profile. They only *add*
profiles, so rolling back is deleting what was added.

## Order

### 1. Inventory — changes nothing

```bash
bash 00-inventory.sh
```

Run this first and read it before anything else. It reports the interfaces,
the default route, whether `192.168.10.0/24` collides with a corporate subnet,
the USB adapter's driver, and whether UHD is installed.

### 1a. Clear any stale profile for that interface

A host may already carry a leftover profile. Check the inventory output for one
whose `ipv4.method` is `auto` with `never-default:no` — that combination can
add a default route if anything on the link answers DHCP.

If it is not activated, deleting it changes nothing live:

```bash
nmcli connection delete USRP        # only if it shows as inactive
```

Leaving it in place means two profiles competing for the same interface.

### 2. USRP link — arms a rollback

```bash
sudo bash 10-usrp-link.sh enp3s0
sudo bash 10-usrp-link.sh enp3s0 192.168.20.1/24   # if .10 collides
```

Gives the USRP-facing interface a static address with no gateway, then pings
the radio and runs `uhd_find_devices`. It **refuses to run** against the
interface holding the default route, and refuses if the subnet is already
routed elsewhere.

A rollback timer is armed *before* the change. If you lose contact the profile
deletes itself and the machine returns to its current state. If all is well,
run the cancel command it prints.

An N210 ships on `192.168.10.2`. The host takes `.1` on the same subnet.

**Give yourself a longer window while debugging.** The default rollback is 7
minutes, which is right for a single confirmed change but short if you are
about to investigate:

```bash
sudo ROLLBACK_SECONDS=1800 bash 10-usrp-link.sh eno1
```

### 3. If the USRP does not answer

```bash
sudo bash 11-usrp-diagnose.sh eno1
```

Read-only. The question it exists to answer is what is actually on the far end
of the cable: a **silent** link is consistent with a powered, idle USRP, while
one carrying DHCP, mDNS or STP is a switch — meaning the cable is in the wrong
socket. It also arpings the radio, checks the neighbour table, and runs UHD
broadcast discovery if UHD is installed.

### 4. Host tuning — before any real capture

```bash
sudo DRY_RUN=1 bash 12-host-tuning.sh eno1     # see what it would do
sudo bash 12-host-tuning.sh eno1
```

Socket buffers, real-time priority for the receive thread, and optionally the
link MTU. Touches no routing, so it cannot affect a remote session. See
*The rate the sounder actually needs* below for why the defaults are not enough.

Note what Ubuntu's `uhd-host` leaves half-done: it installs
`/etc/security/limits.d/uhd.conf` granting `@usrp` an rtprio limit, but never
creates the `usrp` group, so the limit applies to nobody. The script creates
the group and adds you to it. **Both only take effect on a new login** — PAM
applies limits at session start, so `newgrp` is not enough. Until then, run
tests under `sudo`, where root is exempt.

### 5. Prove the receive path

```bash
sudo bash 13-usrp-rx-test.sh 192.168.10.3
```

Reads the clock and GPS sensors, then runs a receive rate ladder (5, 12.5,
25 MS/s) and counts overflows. `uhd_usrp_probe` only proves the radio answers
control packets; this proves it can actually deliver data at the rate the
sounder runs at.

It prefers UHD's C++ `benchmark_rate`, but **Ubuntu's `uhd-host` ships the
utilities without the examples**, so `benchmark_rate` is normally absent. It
then falls back to `rx_rate_test.py`, which measures the same thing through
`python3-uhd`:

```bash
sudo apt-get install -y python3-uhd
```

Overflows are the verdict — UHD states explicitly when it discarded data. The
achieved rate is printed as a cross-check, and only counts as a failure below
90% of the configured rate; a percent or two is the measurement, not the radio.

### 6. Host clock

```bash
sudo bash 14-time-sync.sh                  # ns1.volgatech.net, the site's server
sudo bash 14-time-sync.sh pool.ntp.org
sudo bash 14-time-sync.sh --from-gps       # no usable NTP: read the radio's GPSDO
```

The first host tested here had `NTP service: inactive` and a clock 3.9 s from
GPS. That does **not** ruin a capture — the sweep starts on the radio's
GPS-disciplined clock — but the host clock still picks which repetition window
is next and names every file, and an unsynchronised laptop drifts tens of
seconds a day. Once the error approaches half a repetition period, the wrong
window gets chosen.

The script resolves and probes the server before changing anything, writes a
`systemd-timesyncd` drop-in, and then waits to see whether synchronisation
actually happens rather than assuming it. `--from-gps` is the fallback for a
site where UDP 123 is blocked: it reads `gps_time` from the radio and sets the
clock once. That is a correction, not discipline — the clock drifts again, so
it belongs in cron if NTP is genuinely unavailable.

Changing the clock mid-run is safe. Captures are scheduled against the radio.

### 7. The sounder as a service the console drives

```bash
DRY_RUN=1 bash 20-console-control.sh       # see what it would do
sudo bash 20-console-control.sh            # the console's user is whoever ran sudo
sudo bash 20-console-control.sh samsung    # or name it
```

On a station the sounder runs as `ionozond-sounder.service`, so closing the
console does not stop sounding and a reboot restarts it. The script runs
`18-install-service.sh` to install and enable the unit, then installs a polkit
rule (`/etc/polkit-1/rules.d/50-ionozond-sounder.rules`) that lets the
console's user start, stop and restart the main unit and named sounder
instances without a password from an active local desktop session, and
adds the user to `systemd-journal` so the console can follow the unit's
journal. The group takes effect at the next login. It also reads, and only
reads, the `target` in each site agent's config and says whether it is
`ionozond-sounder.service`. Nothing is started: the console's START does that.

The unit reads `~/.config/dsChirp/sounder.env`, which the console writes
before every START with the receiver and radio address from its parameters
dialog. polkit older than 0.106 cannot limit a grant to one unit, so on such a
host the script installs no rule and says so.

## Dual receiver stations

`18-install-service.sh` also installs `ionozond-sounder@.service`. Every
instance reads `/etc/default/ionozond` followed by
`/etc/default/ionozond-<instance>`. Share `IONOZOND_CONFIG` for the schedule
and set a separate `IONOZOND_ARCHIVE`, `IONOZOND_STATION_ID` and
`SOUNDER_RECEIVER` in each instance file. Optional overrides are
`SOUNDER_SAMPLE_RATE` and `SOUNDER_CENTER_FREQ` in Hz, `SOUNDER_GAIN` in dB,
and `SOUNDER_ANTENNA`. Use `n210-gpsdo` for `@usrp` and
`hackrf` or `soapy-lime` for the USB receiver. Set `f0` to the actual
transmitter sweep start in the shared schedule. With `cf='auto'`, the
HackRF uses the selected sample rate to choose the receive band. The
HackRF backend accepts 2–20 MS/s. Use at most 12.5 MS/s on 666's USB 2.0
connection.

On 666, install the `hackrf` package for `hackrf_transfer` and use stock
HackRF One firmware. Put these settings in `/etc/default/ionozond-hackrf`.

```ini
SOUNDER_RECEIVER=hackrf
SOUNDER_SAMPLE_RATE=12500000
IONOZOND_ARCHIVE=/var/lib/ionozond/hackrf
IONOZOND_STATION_ID=yoshkar-ola-2-hackrf
```

On the ZBook, install `python3-soapysdr`, `soapysdr-tools`,
`soapysdr-module-lms7` and `limesuite-udev`. Put these settings in
`/etc/default/ionozond-lime`.

```ini
SOUNDER_RECEIVER=soapy-lime
SOAPY_DEVICE=driver=lime,serial=0009083401892807
SOUNDER_SAMPLE_RATE=25000000
IONOZOND_ARCHIVE=/var/lib/ionozond/lime
IONOZOND_STATION_ID=yoshkar-ola-1-lime
```

The N210 instance publishes its GPSDO-minus-host offset to
`/var/lib/ionozond/gpsdo-offset.json`. The USB instance uses the host NTP
clock if the measurement is missing or over 15 minutes old. The HackRF
applies the offset to the schedule and capture-size probe times, retaining
the USB and write latency of the existing estimate. LimeSDR requires
timestamps on received sample buffers. Reserve `--time-from-usrp` for the
single-receiver setup where the HackRF can open the N210 itself.

When moving the N210 to `ionozond-sounder@usrp`, stop and disable
`ionozond-sounder.service` first. Configure each site agent with its own
station ID and its corresponding unit as the target. The default prune and
NAS timers use the shared archive settings.

After rebuilding the console with `bash tools/build-native.sh`, rerun
`20-console-control.sh` with sudo to update polkit and `19-install-desktop.sh`
as the operator to install menu entries for any new instance defaults files.
Open **ionozond (hackrf)** or **ionozond (lime)** alongside the main console,
or pass `--instance hackrf` or `--instance lime` to the binary. The title,
START and STOP, and journal follow the selected unit. The named window seeds
its own INIs from the main console on first launch and takes its initial
archive from `IONOZOND_ARCHIVE`. Its schedule and parameter edits affect
the console display. The service uses its own `SOUNDER_RECEIVER` and
`IONOZOND_CONFIG` from the environment files, including a shared schedule
when configured.

## UHD on Ubuntu 24.04

```bash
sudo apt-get install -y uhd-host tcpdump iputils-arping
```

Ubuntu 24.04 ships UHD 4.6.0, which still supports the N2xx family — discovery
reports them as `type: usrp2`.

### The images downloader is broken, and it does not matter

A bare `uhd_images_downloader` tries to fetch **every** image set and dies on
the first one missing from the server — an X410 FPGA image, nothing to do with
an N210. Narrowing it to the right target does not help, because the N210
images are gone from that cache too:

```
[ERROR] URL does not exist: https://files.ettus.com/binaries/cache/
        usrp2/fpga-6bea23d/usrp2_n210_fpga_default-g6bea23d.zip
```

Both failures are server-side: the manifest shipped with UHD 4.6 points at
paths Ettus no longer serves. Nothing on the host can fix it.

**It is almost certainly not needed.** UHD compares firmware and FPGA
compatibility numbers when it opens a device and refuses outright on a
mismatch. So a probe that *completes* is proof the images are already right —
you never have to reason about version numbers yourself.

If a future radio does need flashing, get `/usr/share/uhd/images` from a
working host, or from the images archive matching your UHD version, rather than
fighting the downloader.

### Probe before flashing

```bash
uhd_usrp_probe --args="addr=192.168.10.3"     # use the address discovery found
```

If the firmware or FPGA does not match the installed UHD, the probe says so
explicitly and refuses. Only then:

```bash
sudo uhd_image_loader --args="type=usrp2,addr=192.168.10.3"
```

### The radio may not be on the factory address

`uhd_find_devices` uses a UDP broadcast to port 49152, so it finds an N210
whatever address it holds. On the first host tested here the radio answered on
**192.168.10.3**, not the factory `192.168.10.2` — ping and arping to `.2`
found nothing at all while the radio was sitting there perfectly healthy.

There is no need to renumber it. Point the tooling at the address it has;
changing a USRP's IP means writing its EEPROM, which is a bigger risk than
using a different number.

Reflashing an N210 over Ethernet is safe to interrupt — it recovers — but let
it finish. This touches the radio, not the host's networking, so it cannot
affect your session.

## The radio on the first host

What `uhd_usrp_probe` reported, recorded because several of these details
change how the sounder must be configured:

| | |
|---|---|
| model | N210r4, hardware rev 2577 |
| serial | E4R24NCUP |
| address | 192.168.10.3 |
| firmware / FPGA | 12.4 / 11.1 — accepted by UHD 4.6, so no flashing |
| RX daughterboard | **LFRX** (0x000f), serial F61D56 |
| TX daughterboard | **LFTX** (0x000e), serial F5C310 |
| RX DSP tuning range | ±50 MHz (100 MHz master clock) |
| GPSDO | **Jackson-Labs FireFly, rev 0.929** — `ref_locked` and `gps_locked` both true |
| position | 56°37.33′ N, 47°53.10′ E (from its own GPGGA) |
| measured | **25.005 MS/s, zero overflows, at MTU 1500** |

Three things follow from that.

**LFRX is the right board and it has no gain.** Direct sampling, DC–30 MHz,
which covers the HF sounding band exactly. But `Gain Elements: None` — there is
no analog gain and no attenuator. Level is set entirely outside the radio, by
the antenna, any preamp, and any pad in front of it. The ADC's digital gain
scales numbers after conversion; it cannot recover a weak signal or protect
against a strong one.

**Pick the subdev explicitly: `A:A`.** LFRX presents four frontends — `A`, `B`,
and the complex pairings `AB` and `BA`. A single antenna on RXA means frontend
`A`: a real input, which the FPGA downconverter turns into proper complex
baseband. Left to itself UHD may select `AB`, which takes I from RXA and Q from
RXB — with nothing on RXB that halves the amplitude and mirrors the spectrum.
This belongs in the sounder's configuration, not just in test commands.

**The GPSDO is worth more here than in most applications.** The dechirp replica
has to track the transmitter's sweep, and absolute time decides where the delay
axis begins — a millisecond of timing error is about 300 km of apparent range.
A free-running TCXO is parts in 10⁶; a locked GPSDO is parts in 10¹¹. Note the
mainboard EEPROM says `gpsdo: none` while UHD detected the FireFly anyway and
switched the references to it: the EEPROM flag was simply never programmed.
Worth confirming `gps_locked` is true — that needs a GPS antenna with sky view,
and `13-usrp-rx-test.sh` reads it.

## The rate the sounder actually needs

The captures in the archive were taken at `sample_rate = 25000000` with
`dec = 625`, giving the 40 kS/s that lands in the `.lfs` file. The decimation
is **host-side**: the dechirp has to see the whole swept band, so the full rate
crosses the Ethernet link.

```
25e6 samples/s x 4 bytes (sc16 over the wire) = 100 MB/s = 800 Mbit/s
```

That is the N210's documented maximum over gigabit Ethernet — the sounder runs
the radio flat out, with no headroom. At that rate the stock settings do not
hold, which is what `uhd_usrp_probe` was complaining about:

- **receive socket stuck at 212992 bytes.** UHD asked for 50 MB. At 100 MB/s
  the default holds about 2 ms; one scheduler hiccup loses samples.
- **`error in pthread_setschedparam`.** UHD could not raise the receive
  thread's priority, so the kernel is free to preempt it mid-burst.
- **frame size 1472**, i.e. MTU 1500 — roughly 68000 packets per second.

`12-host-tuning.sh` fixes the first two and offers the third; `13-usrp-rx-test.sh`
measures whether it worked. Some USB Ethernet adapters cap the MTU at 1500; the
onboard NIC usually does not. 25 MS/s is reachable without jumbo frames, just
at a higher cost in CPU — which matters on this host, an i7-2760QM from 2011.

### Raising the MTU is not enough on its own

With `eno1` and the `usrp-link` profile both at 9000, UHD still reported:

```
[INFO] [USRP2] Current recv frame size: 1472 bytes
```

1472 is 1500 minus the IP and UDP headers — the default. UHD does not take the
frame size from the interface for the N2xx UDP transport; you have to ask for
it in the **device arguments**:

```bash
uhd_usrp_probe --args="addr=192.168.10.3,recv_frame_size=8000" 2>&1 | grep "frame size"
```

**That probe is not proof.** It reports what UHD agreed to, not what the link
can carry — a probe exchanges a handful of small control packets and never
streams. On the first host tested here it cheerfully reported 8000 and then a
capture died after 975 samples with dropped packets. Confirm with something
that actually moves data:

```bash
sudo python3 rx_rate_test.py --args "addr=192.168.10.3,recv_frame_size=8000" --duration 10
```

Only if that ladder is clean at 25 MS/s should the argument be given to
everything else:

```bash
sudo python3 tools/rx_dechirp.py     --args "addr=192.168.10.3,recv_frame_size=8000,num_recv_frames=512"     --config ~/chirp_config.py --outdir ~/ionograms
```

If the rate test drops packets, something along the path is not passing large
frames despite the MTU — the NIC's receive path, the driver, or the radio — and
the honest answer is to leave it alone. **25 MS/s is reachable at MTU 1500**:
the run that produced a clean 250-second sounding on this host did so with the
default 1472-byte frames. Jumbo frames are a CPU optimisation, not a
requirement, and not worth a failed capture.

## Disk

A 250 s capture is ~80 MB, and at `rep=300` one station writes about **23 GB a
day**. On a 120 GB SSD that is under a week of raw data.

Generate `.lfp` sidecars as captures land — they are ~2000× smaller, and the
console reads them in preference. Keep sidecars indefinitely and rotate the raw
captures off to the storage server on the corporate LAN.

## The corporate proxy — last

Only needed if you want package installs or internet **over the wired
interface**. If WiFi already has internet, you may not need it at all for
bring-up.

When you do configure it:

- **Do not put the password in a file that could reach the repository.**
  `/etc/apt/apt.conf.d/95proxy` should be `chmod 600`, and it should never be
  inside a git working tree.
- Prefer a per-tool proxy over a system-wide one. A system-wide
  `http_proxy` in `/etc/environment` is picked up by things you did not intend
  — including, potentially, the remote-access client, which is exactly what you
  cannot afford to break.
- If the proxy needs your domain credentials, treat that as a reason to keep it
  narrow: `apt` only, set for a single command, rather than exported globally.

```bash
# one command only, nothing persisted
sudo http_proxy="http://USER:PASS@proxy.example:3128" \
     https_proxy="http://USER:PASS@proxy.example:3128" \
     apt-get update
```
