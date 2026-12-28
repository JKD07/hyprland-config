"""Read Linux system metrics without subprocesses."""

from concurrent.futures import ThreadPoolExecutor
from heapq import nsmallest
from pathlib import Path
from typing import NamedTuple
import os
import re


_PROC = Path("/proc")
_LOCAL_FILESYSTEMS = frozenset({
    "bcachefs", "btrfs", "erofs", "exfat", "ext2", "ext3", "ext4", "f2fs",
    "jfs", "nilfs2", "ntfs", "ntfs3", "reiserfs", "squashfs", "udf", "vfat", "xfs", "zfs",
})
_MOUNT_ESCAPE = re.compile(r"\\([0-7]{3})")
_RSS = re.compile(rb"^VmRSS:[ \t]+([0-9]{1,20})[ \t]+kB$", re.M)
_PSS = re.compile(rb"^Pss:[ \t]+([0-9]{1,20})[ \t]+kB$", re.M)


class MemoryUser(NamedTuple):
    name: str
    used: int
    count: int


class Volume(NamedTuple):
    label: str
    used: int
    total: int
    available: int


def cpu_ticks():
    try:
        with (_PROC / "stat").open(encoding="ascii") as stream:
            fields = stream.readline().split()
        if len(fields) < 5 or fields[0] != "cpu":
            return None
        # guest and guest_nice are already included in user and nice.
        ticks = [int(field) for field in fields[1:9]]
    except (OSError, ValueError):
        return None
    if min(ticks) < 0:
        return None
    total = sum(ticks)
    return total - sum(ticks[3:5]), total


def cpu_fraction(previous, current):
    if previous is None or current is None:
        return None
    busy = current[0] - previous[0]
    total = current[1] - previous[1]
    if total > 0 and 0 <= busy <= total:
        return busy / total
    return None


def cpu_model():
    hardware = ""
    try:
        with (_PROC / "cpuinfo").open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                key, _, value = line.partition(":")
                key = key.strip()
                if key == "model name" and (model := value.strip()):
                    return model
                if key == "Hardware":
                    hardware = value.strip()
    except OSError:
        return ""
    return hardware


def memory():
    total = available = None
    try:
        with (_PROC / "meminfo").open(encoding="ascii") as stream:
            for line in stream:
                match line.split():
                    case ["MemTotal:", value, "kB"]:
                        total = int(value)
                    case ["MemAvailable:", value, "kB"]:
                        available = int(value)
                if total is not None and available is not None:
                    break
    except (OSError, ValueError):
        return None
    if total and available is not None and 0 <= available <= total:
        return (total - available) * 1024, total * 1024
    return None


def _process_memory(path):
    try:
        status = (path / "status").read_bytes()
    except OSError:
        return None
    rss = _RSS.search(status)
    if not rss:  # Kernel threads have no VmRSS.
        return None
    try:
        name = os.path.basename(os.readlink(path / "exe")).removesuffix(" (deleted)")
    except OSError:
        match = re.search(rb"^Name:(.*)$", status, re.M)
        name = match[1].decode(errors="replace").strip() if match else ""
    if not name:
        return None
    # PSS splits shared pages between processes. Protected processes may expose only RSS.
    try:
        pss = _PSS.search((path / "smaps_rollup").read_bytes())
    except OSError:
        pss = None
    return name, int((pss or rss)[1]) * 1024


def memory_users(limit):
    if limit <= 0:
        return ()
    totals = {}
    try:
        paths = (path for path in _PROC.iterdir() if path.name.isdecimal())
        # Rollups walk page tables; keep a few in flight without monopolizing the machine.
        with ThreadPoolExecutor(max_workers=4) as readers:
            for reading in readers.map(_process_memory, paths):
                if not reading:
                    continue
                name, used = reading
                if used:
                    previous, count = totals.get(name, (0, 0))
                    totals[name] = previous + used, count + 1
    except OSError:
        return ()

    users = []
    for name in nsmallest(limit, totals, key=lambda name: (-totals[name][0], name)):
        label = "".join(char if char.isprintable() else "�" for char in name)
        users.append(MemoryUser(label, *totals[name]))
    return tuple(users)


class _Mount(NamedTuple):
    id: str
    parent: str
    point: str
    device: str
    filesystem: str


def _mounts():
    mounts = {}
    with (_PROC / "self/mountinfo").open(encoding="utf-8", errors="surrogateescape") as stream:
        for line in stream:
            left, separator, right = line.partition(" - ")
            fields = left.split()
            if separator and len(fields) >= 6 and (filesystem := right.split(maxsplit=1)):
                mount_id, parent, device, _, point = fields[:5]
                point = _MOUNT_ESCAPE.sub(lambda match: chr(int(match[1], 8)), point)
                mounts[mount_id] = _Mount(mount_id, parent, point, device, filesystem[0])
    root = None
    children = {}
    for mount in mounts.values():
        if mount.parent == mount.id or mount.parent not in mounts:
            if mount.point == "/":
                root = mount
        else:
            children.setdefault(mount.parent, []).append(mount)
    return root, children


def _mount_at(path, mount, children):
    # Walk parents in mount order so an overmount hides the old descendants.
    while child := min(
        (child for child in children.get(mount.id, ())
         if path == child.point or path.startswith(child.point.rstrip("/") + "/")),
        key=lambda child: len(child.point), default=None,
    ):
        mount = child
    return mount


def storage():
    try:
        root, children = _mounts()
    except OSError:
        return ()
    if root is None:
        return ()

    volumes = []
    seen = set()
    # shortcut: use the configured home path without following symlinks, until a symlinked home needs reporting.
    for label, path in (("System", "/"), ("Home", os.path.expanduser("~"))):
        if not os.path.isabs(path):
            continue
        mount = _mount_at(os.path.normpath(path), root, children)
        if mount.filesystem not in _LOCAL_FILESYSTEMS or mount.device in seen:
            continue
        try:
            usage = os.statvfs(mount.point)
        except OSError:
            continue
        if usage.f_blocks <= 0 or usage.f_frsize <= 0:
            continue
        seen.add(mount.device)
        volumes.append(Volume(label, (usage.f_blocks - usage.f_bfree) * usage.f_frsize,
                              usage.f_blocks * usage.f_frsize, usage.f_bavail * usage.f_frsize))
    return tuple(volumes)
