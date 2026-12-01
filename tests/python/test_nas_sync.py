import os
import random
import time

import nas_sync

DAY = "2026.11.30"


def quiet(_line):
    pass


def aged(folder, name, days):
    """A file called `name` in `folder`, last written `days` ago."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(name.encode("ascii"))
    then = time.time() - days * 86400.0
    os.utime(str(path), (then, then))
    return path


def copied(nas, path):
    """A NAS copy of `path`, under the same name and of the same size."""
    nas.mkdir(parents=True, exist_ok=True)
    (nas / path.name).write_bytes(path.read_bytes())


def verified(paths, dest, day, _ssh, _log):
    """What `rsync -c` would say: the paths whose NAS copy matches `paths`."""
    found = set()
    for path in paths:
        copy = os.path.join(dest, day, os.path.basename(path))
        if os.path.exists(copy) and os.path.getsize(copy) == os.path.getsize(path):
            found.add(path)
    return found


def table(tmp_path, *entries):
    """A mountinfo file holding `entries`, each a (mount point, fstype, source)."""
    lines = ["%d 1 0:%d / %s rw,relatime shared:%d - %s %s rw\n"
             % (40 + i, 30 + i, point, i, fstype, source)
             for i, (point, fstype, source) in enumerate(entries)]
    path = tmp_path / "mountinfo"
    path.write_text("".join(lines))
    return str(path)


def share(tmp_path):
    """A mount point that exists, named at random, as the kernel would print it."""
    point = tmp_path / ("ionozond_%dtb" % random.randint(2, 99))
    point.mkdir()
    return os.path.realpath(str(point))


def test_fired_automount_resolves_to_the_share_stacked_on_it(tmp_path):
    point = share(tmp_path)
    source = "//10.%d.%d.%d/archive" % tuple(random.randint(1, 254) for _ in range(3))
    mounts = table(tmp_path, ("/", "ext4", "/dev/sda2"), (point, "autofs", "systemd-1"), (point, "cifs", source))
    assert nas_sync.mount_entry_for(point, mounts) == (point, "cifs"), "a share mounted over its automount trigger was read as the trigger"


def test_unfired_automount_still_resolves_to_its_trigger(tmp_path):
    point = share(tmp_path)
    mounts = table(tmp_path, ("/", "ext4", "/dev/nvme0n1p%d" % random.randint(1, 9)), (point, "autofs", "systemd-1"))
    assert nas_sync.mount_entry_for(point, mounts) == (point, "autofs"), "an automount with nothing behind it was not read as a bare trigger"


def test_old_lfp_with_a_verified_nas_copy_is_deleted_locally(tmp_path):
    local = tmp_path / "ionograms" / DAY
    sidecar = aged(local, "cyprus1_20261129_120010.lfp", 40)
    copied(tmp_path / "nas" / DAY, sidecar)
    nas_sync.prune_products(DAY, str(local), str(tmp_path / "nas"), None, 30.0, True, quiet, verify=verified)
    assert not sidecar.exists(), "the old .lfp was not deleted"


def test_old_lfp_without_a_nas_copy_is_kept(tmp_path):
    local = tmp_path / "ionograms" / DAY
    sidecar = aged(local, "cyprus1_20261129_120010.lfp", 40)
    nas_sync.prune_products(DAY, str(local), str(tmp_path / "nas"), None, 30.0, True, quiet, verify=verified)
    assert sidecar.exists(), "an .lfp the NAS does not have was deleted"


def test_recent_lfp_is_kept(tmp_path):
    local = tmp_path / "ionograms" / DAY
    sidecar = aged(local, "cyprus1_20261129_120010.lfp", 2)
    copied(tmp_path / "nas" / DAY, sidecar)
    nas_sync.prune_products(DAY, str(local), str(tmp_path / "nas"), None, 30.0, True, quiet, verify=verified)
    assert sidecar.exists(), "an .lfp inside the keep window was deleted"


def test_old_lfs_partial_is_deleted(tmp_path):
    local = tmp_path / "ionograms" / DAY
    wreck = aged(local, "cyprus1_20261129_120015.lfs.partial", 40)
    nas_sync.prune_partials(str(local), True, quiet)
    assert not wreck.exists(), "the old .lfs.partial was not deleted"


def test_fresh_lfs_partial_is_kept(tmp_path):
    local = tmp_path / "ionograms" / DAY
    wreck = aged(local, "cyprus1_20261129_120015.lfs.partial", 0.2)
    nas_sync.prune_partials(str(local), True, quiet)
    assert wreck.exists(), "a .lfs.partial still being written was deleted"
