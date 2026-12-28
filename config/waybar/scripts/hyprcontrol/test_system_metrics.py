from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import system_metrics as metrics


_USAGE = SimpleNamespace(f_blocks=120, f_bfree=40, f_bavail=30, f_frsize=1024)
_ROOT = "1 0 0:37 /root / rw - btrfs /dev/dm-0 rw\n"


class SystemMetricsTest(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.proc = Path(directory)
        (self.proc / "self").mkdir()
        self.enterContext(patch.object(metrics, "_PROC", self.proc))
        self.enterContext(patch.dict(metrics.os.environ, {"HOME": "/home/tester"}))

    def write(self, name, data):
        (self.proc / name).write_text(data, encoding="ascii")

    def test_cpu_uses_total_delta_without_double_counting_guest(self):
        self.write("stat", "cpu  100 20 30 400 40 3 2 5 80 10\ncpu0 0 0 0 0\n")
        previous = metrics.cpu_ticks()
        self.assertEqual(previous, (160, 600))
        self.write("stat", "cpu  126 22 32 450 60 3 2 5 105 11\n")
        current = metrics.cpu_ticks()
        self.assertEqual(current, (190, 700))
        self.assertEqual(metrics.cpu_fraction(previous, current), 0.3)
        self.assertEqual(metrics.cpu_fraction(current, (190, 800)), 0.0)
        for a, b in ((None, current), (current, None), (current, current),
                     (current, previous), (current, (189, 800)), (current, (240, 720))):
            self.assertIsNone(metrics.cpu_fraction(a, b))

    def test_cpu_model_distinguishes_model_from_processor_index(self):
        self.write("cpuinfo", "processor : 0\nmodel name : A CPU\n")
        self.assertEqual(metrics.cpu_model(), "A CPU")
        self.write("cpuinfo", "processor : 0\nHardware : An ARM board\n")
        self.assertEqual(metrics.cpu_model(), "An ARM board")

    def test_memory_uses_available_not_free(self):
        self.write("meminfo", "MemTotal: 1000 kB\nMemFree: 30 kB\nMemAvailable: 600 kB\n")
        self.assertEqual(metrics.memory(), (409600, 1024000))
        self.write("meminfo", "MemTotal: 1000 kB\nMemFree: 30 kB\n")
        self.assertIsNone(metrics.memory())

    def process(self, pid, name, rss, *, exe=None, rollup=None):
        path = self.proc / str(pid)
        path.mkdir()
        self.write(f"{pid}/status", f"Name:\t{name}\nVmRSS:\t {rss} kB\n")
        if exe:
            (path / "exe").symlink_to(exe)
        if rollup:
            self.write(f"{pid}/smaps_rollup", rollup)

    def test_memory_users_rank_shared_pages_by_executable_before_limiting(self):
        self.process(1, "Browser", 200, exe="/opt/browser", rollup="Pss:\t40 kB\n")
        self.process(2, "Renderer", 150, exe="/opt/browser (deleted)", rollup="Pss:\t30 kB\n")
        self.process(3, "editor", 80)
        self.process(4, "player", 500, rollup="Rss: 500 kB\nPss: 60 kB\nPss_Anon: 20 kB\n")
        self.assertEqual(metrics.memory_users(2), (metrics.MemoryUser("editor", 80 * 1024, 1),
                                                   metrics.MemoryUser("browser", 70 * 1024, 2)))

    def test_memory_users_fall_back_locally_and_sort_ties_by_name(self):
        self.process(1, "z\tapp", 50, rollup="Pss: -1 kB\n")
        self.process(2, "helper", 50, exe="/bin/a\napp")
        (self.proc / "2/smaps_rollup").mkdir()
        self.process(3, "idle", 100, rollup="Pss: 0 kB\n")
        self.assertEqual(metrics.memory_users(5), (metrics.MemoryUser("a�app", 51200, 1),
                                                   metrics.MemoryUser("z�app", 51200, 1)))
        self.assertEqual(metrics.memory_users(0), ())

    def test_memory_users_skip_missing_or_invalid_processes(self):
        (self.proc / "1").mkdir()
        (self.proc / "2").mkdir()
        self.write("2/status", "Name:\tkthread\n")
        self.process(3, "bad", "unknown")
        self.process(4, "", 100)
        self.write("self/status", "Name:\talias\nVmRSS: 100 kB\n")
        self.assertEqual(metrics.memory_users(5), ())

    def test_mount_stats_use_fragment_size_and_preserve_reserved_space(self):
        home = "/local disks/tester"
        self.write("self/mountinfo", _ROOT + r"2 1 259:1 / /local\040disks rw - ext4 /dev/sda1 rw" + "\n")
        with patch.dict(metrics.os.environ, {"HOME": home}), patch.object(metrics.os, "statvfs", return_value=_USAGE):
            volumes = metrics.storage()
        self.assertEqual(volumes, (metrics.Volume("System", 81920, 122880, 30720),
                                   metrics.Volume("Home", 81920, 122880, 30720)))

    def test_btrfs_subvolumes_share_one_storage_pool(self):
        self.write("self/mountinfo", _ROOT + "2 1 0:37 /home /home rw - btrfs /dev/dm-0 rw\n")
        with patch.object(metrics.os, "statvfs", return_value=_USAGE) as stat:
            self.assertEqual([volume.label for volume in metrics.storage()], ["System"])
        stat.assert_called_once_with("/")

    def test_remote_overmount_hides_local_descendants(self):
        self.write("self/mountinfo", _ROOT + "2 1 259:1 / /home/tester rw - ext4 /dev/sda1 rw\n"
                   "3 1 0:72 / /home rw - nfs server:/export rw\n"
                   "4 1 0:73 / /other rw - fuse.sshfs server:/ rw\n")
        with patch.object(metrics.os, "statvfs", return_value=_USAGE) as stat:
            self.assertEqual([volume.label for volume in metrics.storage()], ["System"])
        stat.assert_called_once_with("/")

    def test_home_remains_available_when_system_stats_fail(self):
        self.write("self/mountinfo", _ROOT + "2 1 259:1 / /home rw - ext4 /dev/sda1 rw\n")
        with patch.object(metrics.os, "statvfs", side_effect=[OSError(), _USAGE]):
            self.assertEqual([volume.label for volume in metrics.storage()], ["Home"])
        self.assertIsNone(metrics.cpu_ticks())
        self.assertEqual(metrics.cpu_model(), "")
        self.assertIsNone(metrics.memory())
