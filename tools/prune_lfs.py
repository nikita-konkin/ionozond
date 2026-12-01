#!/usr/bin/env python3
"""Delete raw .lfs captures whose derived products exist.

    python3 prune_lfs.py ~/ionograms                 # dry run, says what it would do
    python3 prune_lfs.py ~/ionograms --apply
    python3 prune_lfs.py ~/ionograms --keep-days 7 --free-gb 40 --apply

Why not simply "delete anything older than N days"
--------------------------------------------------
Because age is not the constraint; the disk is. A fixed window either wastes
space when the archive is small or overruns when it is not, and the operator
finds out which only when a sounding fails for want of room.

So this takes two numbers and deletes oldest-first:

  --keep-days   a FLOOR. Captures newer than this are never deleted, whatever
                the disk looks like. This is the reprocessing window: how far
                back you can still change fft_count or re-derive the gate.
  --free-gb     a CEILING. Nothing is deleted at all while there is already
                this much free. Only when free space falls below it does
                pruning start, and it stops as soon as the target is met.

With the defaults, a disk with room does nothing and a disk under pressure
frees exactly as much as it needs, oldest first. Set --free-gb 0 to prune
purely by age.

What must be true before a capture is deleted
---------------------------------------------
Both derived products must exist, be newer than the capture, and -- for the
HDF5 -- actually open and carry the datasets that make it usable. An .h5 that
was half-written when the machine lost power is worse than none, because it
looks like a successful archive.

A capture with no .h5 is never deleted, even when it is ancient. Pruning
without the archive is the one irreversible mistake here: the .lfp keeps only
the gated dB array, so a capture pruned against a sidecar alone can never be
reprocessed at a different gate, window or FFT length.

The archive's power spectrogram is not the whole of it either. The capture is
the last copy of the voltage, and what survives of that is the echo window
python/echo_window.py appends to the .h5. So a capture whose archive lacks its
window has one cut, and verified against the capture, before it goes; if that
fails, it stays. Old captures from before the window existed are caught the
same way. --no-echo-window restores the power-only rule.
"""

import argparse
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "python"))

# Why a capture is kept when its archive has no echo window. One string,
# because the sweep's summary, the pruner's report and the tests all look
# for it.
NO_WINDOW = "no echo window in the .h5"

# What the sounder's own sweep may spend cutting missing windows, per sweep.
# The sweep runs in the ~50 s between the end of one 250 s capture and the
# start of the next, and a window with its verification takes several
# seconds, so a backlog -- captures kept from before the window existed, or
# whose cut failed -- would otherwise push the next sounding late. What is
# left over waits for the next sweep, or for the timer, which has no budget.
BACKFILL_BUDGET_S = 15.0

# A derived product written this many seconds before the capture still counts
# as current, not stale. Restores and bulk rebuilds write the sidecar and the
# archive a heartbeat before the capture -- 666's Oct-18 backfill left the
# .lfp a millisecond older than its .lfs -- which is not the re-capture the
# "older than the capture" check is hunting for.
MTIME_SLACK_S = 2.0


def sidecar_of(lfs):
    return os.path.splitext(lfs)[0] + ".lfp"


def archive_of(lfs):
    """The .h5 beside a capture, or None if it is not there.

    Found by reading the header rather than by rewriting the name: the archive
    is named for the epoch in that header (`lfm_ionogram-tx-rx-ch0-000-<t0>.h5`)
    while the capture is named for its UTC wall clock.
    """
    import h5_archive
    import lfp_products

    try:
        header = lfp_products.read_lfs_header(lfs)
    except Exception:
        return None
    meta = {"tx_name": header["tx_name"], "rx_name": header["rx_name"],
            "start_epoch": header["start_epoch"]}
    candidate = h5_archive.archive_for(lfs, meta)
    return candidate if os.path.exists(candidate) else None


def archive_is_sound(path):
    """Delegated, so this and the sounder's own immediate delete cannot come
    to different conclusions about the same file."""
    import h5_archive
    return h5_archive.is_sound(path)


def load_window_writer():
    """python/echo_window.py, or the reason it cannot be had."""
    import echo_window
    echo_window._h5py()             # raises with the apt-get line if absent
    return echo_window


def has_window(path):
    import echo_window
    return echo_window.has_window(path)


def cut_window(lfs, arc, writer, full=False):
    """Cut a capture's echo window into its archive, verified. (ok, why, report).

    `ok` is True when the capture may go: the window is in the archive and
    was checked against the capture -- the stored filter meets its spec, a
    re-cut gives the stored samples, the power it re-derives matches the
    capture's -- or the sounding had nothing to keep, which is the one case
    `report` is None. Reading the bytes back proves they reached the disk;
    only the check proves they are the right bytes, and the capture is about
    to be the only thing that could tell.

    The sounder's immediate delete decides through this too, so the two
    deletions cannot disagree about when the voltage is safe.
    """
    try:
        report = writer.write(lfs, into=arc, full=full, check=True)
    except writer.NoEchoError as exc:
        return True, str(exc), None
    except Exception as exc:
        return False, "echo window failed (%s)" % exc, None
    ok, problems, _metrics = report.get("verification",
                                        (False, ["no verification"], {}))
    if not ok:
        return False, ("echo window failed verification (%s)"
                       % "; ".join(problems)), report
    return True, "", report


def backfill(lfs, mtime, keep_before, writer, full=False):
    """Give a capture the window its archive lacks, then classify it again."""
    ok, why, report = cut_window(lfs, archive_of(lfs), writer, full)
    if not ok:
        return False, why
    # No echo, no window, and there never will be one: judged on the rest.
    return classify(lfs, mtime, keep_before, window=report is not None)


def scan(root):
    """Every .lfs under root, oldest first by mtime."""
    found = []
    for where, _dirs, files in os.walk(root):
        for name in sorted(files):
            if name.endswith(".lfs"):          # never .lfs.partial
                path = os.path.join(where, name)
                try:
                    found.append((os.path.getmtime(path), path,
                                  os.path.getsize(path)))
                except OSError:
                    pass
    found.sort()
    return found


def classify(lfs, mtime, keep_before, window=False):
    """Why this capture may or may not be deleted.

    With `window`, the archive must also carry the capture's echo window.
    Only ever reads: cutting a missing window is backfill()'s, so that a dry
    run stays one.
    """
    if mtime > keep_before:
        return False, "inside the keep window"

    side = sidecar_of(lfs)
    if not os.path.exists(side):
        return False, "no .lfp"
    if os.path.getmtime(side) < mtime - MTIME_SLACK_S:
        return False, ".lfp older than the capture"

    arc = archive_of(lfs)
    if arc is None:
        return False, "no .h5 archive"
    if os.path.getmtime(arc) < mtime - MTIME_SLACK_S:
        return False, ".h5 older than the capture"
    sound, why = archive_is_sound(arc)
    if not sound:
        return False, ".h5 %s" % why
    if window and not has_window(arc):
        return False, NO_WINDOW

    return True, ""


def sweep_aged(root, keep_hours, log=None, apply=True, writer=None,
               full=False, budget_s=BACKFILL_BUDGET_S):
    """Delete every capture older than `keep_hours` that has sound products.

    This is the sounder's own retention sweep, not the disk-pressure pruner:
    one number, no free-space target, and it runs between soundings rather
    than on a timer. It shares classify() with main() so that a capture the
    operator's settings would keep and one the timer would keep are the same
    capture.

    `writer` is the sounder's echo-window writer, None when it keeps no
    window. With one, a capture must have its window before it goes, and a
    missing one is cut -- for at most `budget_s` per sweep, as the full
    voltage with `full`.

    Returns (removed, bytes_freed).
    """
    if keep_hours <= 0:
        return 0, 0
    keep_before = time.time() - keep_hours * 3600.0
    window = writer is not None
    began = time.time()
    removed = 0
    freed = 0
    blocked = {}
    for mtime, path, size in scan(root):
        if mtime > keep_before:
            break                      # scan() is oldest-first; so is the rest
        ok, why = classify(path, mtime, keep_before, window)
        if (not ok and why == NO_WINDOW and apply
                and time.time() - began < budget_s):
            ok, why = backfill(path, mtime, keep_before, writer, full)
        if not ok:
            blocked[why] = blocked.get(why, 0) + 1
            continue
        if apply:
            try:
                os.remove(path)
            except OSError as exc:
                if log:
                    log("  *** could not delete %s: %s"
                        % (os.path.basename(path), exc))
                continue
        removed += 1
        freed += size

    if log and removed:
        log("  retention %d capture%s past %.1f h deleted, %.1f MB freed"
            % (removed, "" if removed == 1 else "s", keep_hours, freed / 1e6))
    # Said once per sweep rather than per file: a capture with no archive is
    # a capture that will never be deleted, and an operator who has asked for
    # a retention window needs to know the window is not being honoured.
    if log:
        stuck = sum(n for why, n in blocked.items() if why != "inside the keep window")
        if stuck:
            worst = max(blocked, key=lambda k: blocked[k] if k != "inside the keep window" else -1)
            log("  retention %d old capture%s kept: %s"
                % (stuck, "" if stuck == 1 else "s", worst))
    return removed, freed


def console_keep_hours(config_path):
    """keep_lfs_hours from the console's generated chirp_config.py, or None.

    Parsed, never executed, the way nas_sync.read_console_config reads it.
    The sounder read the same file, so the pruner's idea of the console's
    window cannot drift from the sounder's.
    """
    import ast
    try:
        with open(config_path, "r", encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=config_path)
    except (IOError, OSError, SyntaxError):
        return None
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1):
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or target.id != "keep_lfs_hours":
            continue
        try:
            return float(ast.literal_eval(node.value))
        except (ValueError, SyntaxError, TypeError):
            return None
    return None


def keep_window_note(keep_days, keep_hours):
    """Which retention setting governs this run, or None.

    keep_lfs_hours drives the sounder's own sweep; --keep-days (PRUNE_KEEP_DAYS)
    is the floor this pruner enforces. They are two windows on the same
    captures, so say which one actually keeps a capture the longer.
    """
    if not keep_hours:
        return None
    days = keep_hours / 24.0
    if days > keep_days:
        return ("keep_lfs_hours %.1f h (%.2f d) is longer than --keep-days "
                "%.1f d, so the console's window governs"
                % (keep_hours, days, keep_days))
    return ("--keep-days %.1f d overrides keep_lfs_hours %.1f h (%.2f d): "
            "captures are kept %.1f days, not %.1f h"
            % (keep_days, keep_hours, days, keep_days, keep_hours))


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("archive", help="the ionograms directory")
    ap.add_argument("--keep-days", type=float, default=7.0,
                    help="never delete captures newer than this (default 7). "
                         "This is the reprocessing window.")
    ap.add_argument("--free-gb", type=float, default=50.0,
                    help="do nothing while at least this much is free; below "
                         "it, delete oldest-first until it is met again "
                         "(default 50). 0 prunes purely by age.")
    ap.add_argument("--apply", action="store_true",
                    help="actually delete. Without it nothing is removed.")
    ap.add_argument("--no-echo-window", action="store_true",
                    help="delete against the power archive alone, as before "
                         "the echo window existed. Without it, a capture "
                         "whose .h5 lacks its window has one cut first, and "
                         "is kept if that fails.")
    ap.add_argument("--full-voltage", action="store_true",
                    help="cut missing windows as the full voltage, the "
                         "sounder's save_raw_voltage (about 69 MB each).")
    opts = ap.parse_args()

    root = os.path.expanduser(opts.archive)
    if not os.path.isdir(root):
        sys.stderr.write("%s is not a directory\n" % root)
        return 2

    usage = shutil.disk_usage(root)
    free_gb = usage.free / 1e9
    want_gb = opts.free_gb

    print("=" * 68)
    print(" pruning %s" % root)
    print("=" * 68)
    print("  disk    %.1f GB free of %.1f GB" % (free_gb, usage.total / 1e9))
    print("  keep    everything from the last %.1f days" % opts.keep_days)
    note = keep_window_note(opts.keep_days, console_keep_hours(
        os.environ.get("IONOZOND_CONFIG", os.path.expanduser("~/chirp_config.py"))))
    if note:
        print("  keep    %s" % note)
    if want_gb > 0:
        print("  target  %.1f GB free" % want_gb)
    else:
        print("  target  none; pruning by age alone")

    # Without its writer a missing window cannot be cut, and a capture whose
    # window is missing is then kept -- not released on the power alone.
    window = not opts.no_echo_window
    writer = None
    if window:
        try:
            writer = load_window_writer()
        except Exception as exc:
            print("  *** no echo-window writer (%s): captures whose .h5 has no"
                  % exc)
            print("  *** window are kept. --no-echo-window deletes them anyway.")
    print("  window  %s" % ("not required" if not window else
                            "required, missing ones cut"
                            + (" as the full voltage" if opts.full_voltage else "")))

    captures = scan(root)
    total_gb = sum(c[2] for c in captures) / 1e9
    print("  found   %d captures, %.1f GB" % (len(captures), total_gb))

    # Is the operator's keep window even possible on this disk?
    #
    # Nothing else here would say so. --keep-days blocks deletion and
    # --free-gb asks for space, and the two can be quietly unsatisfiable: on a
    # 117 GB disk carrying 23 GB of captures a day, seven days is 161 GB and
    # no amount of pruning reaches it. The run then reports "still short of
    # the target" every hour, which reads like a fault rather than a setting.
    daily_gb = 0.0
    if len(captures) > 1:
        span_days = (captures[-1][0] - captures[0][0]) / 86400.0
        if span_days > 0.25:
            daily_gb = total_gb / span_days
    if daily_gb > 0:
        # What the captures may occupy once the free target is met.
        budget_gb = free_gb + total_gb - want_gb
        sustainable = budget_gb / daily_gb
        print("  rate    %.1f GB/day, so the disk holds about %.1f days of captures"
              % (daily_gb, max(0.0, sustainable)))
        if sustainable < opts.keep_days:
            print()
            print("  *** --keep-days %.1f cannot be met here. Keeping that long"
                  % opts.keep_days)
            print("  *** needs %.0f GB of captures and only %.0f GB is available"
                  % (opts.keep_days * daily_gb, max(0.0, budget_gb)))
            print("  *** once %.0f GB is left free. Either lower --keep-days to"
                  % want_gb)
            print("  *** about %.1f, or lower --free-gb." % max(0.5, sustainable))

    if want_gb > 0 and free_gb >= want_gb:
        print()
        print("  Nothing to do: already above the target with %.1f GB to spare."
              % (free_gb - want_gb))
        return 0

    keep_before = time.time() - opts.keep_days * 86400.0
    need_gb = (want_gb - free_gb) if want_gb > 0 else float("inf")

    freed = 0.0
    removed = 0
    blocked = {}
    print()
    for mtime, path, size in captures:
        if want_gb > 0 and freed >= need_gb:
            break
        ok, why = classify(path, mtime, keep_before, window)
        cut_first = not ok and why == NO_WINDOW and writer is not None
        if cut_first and opts.apply:
            ok, why = backfill(path, mtime, keep_before, writer,
                               opts.full_voltage)
        elif cut_first:
            ok = True              # a dry run cuts nothing; say what it would do
        if not ok:
            blocked[why] = blocked.get(why, 0) + 1
            continue

        gb = size / 1e9
        age = (time.time() - mtime) / 86400.0
        if opts.apply:
            try:
                os.remove(path)
            except OSError as exc:
                print("  *** %s: %s" % (os.path.basename(path), exc))
                continue
        print("  %-44s %5.1f d  %6.1f MB%s"
              % (os.path.basename(path), age, size / 1e6,
                 "" if opts.apply else
                 "   [dry run, window cut first]" if cut_first else
                 "   [dry run]"))
        freed += gb
        removed += 1

    print()
    print("  %s %d capture%s, %.2f GB"
          % ("removed" if opts.apply else "would remove", removed,
             "" if removed == 1 else "s", freed))
    if blocked:
        print()
        print("  kept:")
        for why in sorted(blocked, key=lambda k: -blocked[k]):
            print("    %-34s %d" % (why, blocked[why]))

    if want_gb > 0 and freed < need_gb:
        print()
        print("  *** still %.1f GB short of the target." % (need_gb - freed))
        print("  *** Everything else is either inside the keep window or has")
        print("  *** no sound .h5 archive with its echo window. Lower")
        print("  *** --keep-days, or check that h5_archive is enabled in the")
        print("  *** sounder's config.")

    if not opts.apply and removed:
        print()
        print("  Nothing was deleted. Re-run with --apply.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
