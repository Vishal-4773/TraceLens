"""Per-device math, native query bindings, sampling cadence and actual Qt selection."""

import ctypes as ct
import os
import time
from types import SimpleNamespace as Row
from unittest import TestCase, skipUnless
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tracelens import pdh
from tracelens.comparison import Comparison, pct, rate_text, summary_rows
from tracelens.performance import (
    Adapter,
    Disk,
    Sampler,
    Snapshot,
    default_adapter,
    default_disk,
    devices,
    disk_rates,
    native_adapters,
    network_rates,
    next_deadline,
)
from tracelens.ui import TEAL, Metric, W


def sample():
    return Snapshot(
        1,
        11.8,
        "Windows processor time",
        21.5,
        689,
        1000,
        {"Disk 0": Disk(24.2, 2000000, 3000000), "Disk 1": Disk(4, 7000000, 0)},
        {"Wi-Fi": Adapter(8e6, 2e6, True), "Ethernet": Adapter(500e6, 1e6, True)},
    )


class DeviceMath(TestCase):
    def test_memory_uses_available_and_nearest_integer(self):
        s = sample()
        self.assertAlmostEqual(s.memory, 68.9)
        self.assertEqual(pct(s.memory), "69%")
        self.assertEqual(pct(69.51), "70%")
        self.assertEqual(pct(68.0), "68%")
        self.assertEqual(pct(0.3), "0.3%")
        self.assertEqual(pct(0.01), "<0.1%")
        self.assertEqual(pct(0), "0%")

    def test_two_nics_separate_directions_and_decimal_bits(self):
        before = {
            "Wi-Fi": Row(bytes_recv=121, bytes_sent=0),
            "Ethernet": Row(bytes_recv=1, bytes_sent=1),
        }
        after = {
            "Wi-Fi": Row(bytes_recv=1250121, bytes_sent=125000),
            "Ethernet": Row(bytes_recv=2000001, bytes_sent=1),
        }
        data = network_rates(before, after, 1.25, {"Wi-Fi": Row(isup=True)})
        self.assertEqual(data["Wi-Fi"], Adapter(8000000, 800000, True))
        self.assertEqual(rate_text(data["Wi-Fi"].receive, True), "8.0 Mbps")
        self.assertEqual(rate_text(data["Wi-Fi"].send, True), "800.0 Kbps")
        self.assertEqual(rate_text(1000000), "1.0 MB/s")
        self.assertEqual(default_adapter(data), "Wi-Fi")

    def test_auto_handles_virtual_interfaces_and_disconnected_wifi(self):
        up = Adapter(1, 1, True)
        items = {"Wi-Fi": Adapter(0, 0, False), "vEthernet (Default Switch)": up, "Ethernet": up}
        self.assertEqual(default_adapter(items), "Ethernet")
        items["Wi-Fi 2"] = up
        self.assertEqual(default_adapter(items), "Wi-Fi 2")

    def test_reset_or_first_sample_does_not_show_zero_or_spike(self):
        old = Row(bytes_recv=100, bytes_sent=250)
        new = Row(bytes_recv=0, bytes_sent=275)
        data = network_rates({"A": old}, {"A": new, "B": new}, 1, {})
        self.assertEqual(data["A"], Adapter(None, 200, None))
        self.assertEqual(data["B"], Adapter(None, None, None))

    def test_disk_time_and_speed_are_independent(self):
        data = disk_rates(
            {},
            {},
            1,
            {
                "idle": {"0 C:": 80.25, "1 D:": 1, "_Total": 75},
                "read": {"0 C:": 7000000, "1 D:": 1200},
                "write": {"0 C:": 1000, "1 D:": 0},
            },
        )
        self.assertEqual(set(data), {"Disk 0", "Disk 1"})
        self.assertEqual(data["Disk 0"], Disk(19.75, 7000000, 1000))
        self.assertEqual(data["Disk 1"], Disk(99, 1200, 0))
        self.assertEqual(default_disk(data), "Disk 0")

    def test_disk_fallback_without_an_active_time_counter(self):
        old = Row(read_bytes=1200, write_bytes=40)
        new = Row(read_bytes=1700, write_bytes=44)
        data = disk_rates({"PhysicalDrive3": old}, {"PhysicalDrive3": new}, 2, {})
        self.assertEqual(data["Disk 3"], Disk(None, 250, 2))
        data = disk_rates(
            {"PhysicalDrive3": old}, {"PhysicalDrive3": new}, 2, {"idle": {"3 F:": 5}}
        )
        self.assertEqual(data["Disk 3"], Disk(95, 250, 2))

    def test_slow_device_sample_uses_real_elapsed_time(self):
        before = ({"PhysicalDrive0": Row(read_bytes=0, write_bytes=3)},
                  {"Wi-Fi": Row(bytes_recv=0, bytes_sent=0)})
        after = ({"PhysicalDrive0": Row(read_bytes=6000, write_bytes=303)},
                 {"Wi-Fi": Row(bytes_recv=3000, bytes_sent=1500)})
        with (
            patch("tracelens.performance.time.monotonic", side_effect=[10, 13]),
            patch.object(Sampler, "counters", side_effect=[before, after]),
            patch("tracelens.performance.available", return_value={}),
            patch("tracelens.performance.pdh.Query", side_effect=OSError),
        ):
            sampler = Sampler(lambda msg: None)
            snap = sampler.read(29, Row(total=1000, available=300))
            self.assertEqual((snap.cpu, snap.memory), (29, 70))
            self.assertEqual(snap.disks["Disk 0"], Disk(None, 2000, 100))
            self.assertEqual(snap.adapters["Wi-Fi"], Adapter(8000, 4000, None))
            sampler.close()

    def test_aggregate_counters_are_labelled_and_unavailable_is_not_zero(self):
        def disk(perdisk, nowrap):
            if perdisk:
                raise PermissionError
            return Row(read_bytes=133, write_bytes=700)
        self.assertEqual(devices(disk, "perdisk", "All disks")["All disks"].write_bytes, 700)
        self.assertFalse(devices(lambda **kw: None, "pernic", "All adapters"))

    def test_native_adapter_fallback_keeps_direction_and_units(self):
        data = {"receive": {"Wireless": 25, "_Total": 25}, "send": {"Wireless": 12}}
        self.assertEqual(native_adapters(data), {"Wireless": Adapter(200, 96, None)})
        self.assertEqual(native_adapters({"receive": {"Bad": None}}), {})

    def test_auto_prefers_devices_with_values(self):
        disks = {"Disk 0": Disk(None, None, None), "Disk 1": Disk(0, 0, 0)}
        self.assertEqual(default_disk(disks), "Disk 1")
        nics = {"Wi-Fi": Adapter(None, None, True), "Ethernet": Adapter(0, 0, True)}
        self.assertEqual(default_adapter(nics), "Ethernet")

    def test_deadlines_no_short_tenth_sample(self):
        deadline = 1
        observed = []
        for idx in range(30):
            tick = deadline + (idx % 5) * 0.008
            observed.append(tick)
            deadline = next_deadline(deadline, tick)
        gaps = [b - a for a, b in zip(observed, observed[1:])]
        self.assertGreater(min(gaps), 0.95)
        self.assertLess(max(gaps), 1.05)
        self.assertEqual(next_deadline(30, 31.2), 32.2)

    def test_delayed_samples_and_recovery(self):
        ram = Row(total=1000, available=311)
        with (
            patch("tracelens.performance.time.monotonic", side_effect=[10, 15, 16]),
            patch.object(Sampler, "counters", return_value=({}, {})),
            patch("tracelens.performance.available", return_value={}),
            patch("tracelens.performance.pdh.Query", side_effect=OSError),
        ):
            sampler = Sampler(lambda msg: None)
            self.assertIsNone(sampler.read(12, ram).cpu)
            good = sampler.read(30, ram)
            self.assertEqual(good.cpu, 30)
            self.assertAlmostEqual(good.memory, 68.9)
            sampler.close()


class FakeLibrary:
    """Simulate PDH on a non-Windows host, including actual ctypes output pointers."""

    def __init__(self):
        self.closed = 0
        self.calls = 0
        self.names = ["0 C:", "_Total", "1 D:"]
        self.buffers = [ct.create_unicode_buffer(name) for name in self.names]
        self.rows = [(0, 72.5), (0, 53), (1, 33)]

    def PdhOpenQueryW(self, ds, context, out):
        out._obj.value = 84
        return 0

    def PdhAddEnglishCounterW(self, q, path, context, out):
        out._obj.value = list(pdh.COUNTERS.values()).index(path) + 1
        return 0

    def PdhCollectQueryData(self, q):
        self.calls += 1
        return 0

    def PdhGetFormattedCounterValue(self, h, flags, kind, out):
        out._obj.status = 0 if h.value == 1 else 0xC0000BC6
        out._obj.number = 24.6
        return 0

    def PdhGetFormattedCounterArrayW(self, h, flags, size, count, buf):
        count._obj.value = len(self.rows)
        if buf is None:
            size._obj.value = len(self.rows) * ct.sizeof(pdh.Item)
            return pdh.MORE_DATA
        for i, (status, value) in enumerate(self.rows):
            buf[i].name = ct.cast(self.buffers[i], ct.c_wchar_p)
            buf[i].value = pdh.Value(status, value if h.value == 3 else value * 10000)
        return 0

    def PdhCloseQuery(self, q):
        self.closed += 1
        return 0


class CounterTests(TestCase):
    def test_pdh_prime_status_filter_wildcard_and_cleanup(self):
        lib = FakeLibrary()
        query = pdh.Query(lib)
        result = query.sample()
        self.assertEqual(lib.calls, 2)
        self.assertEqual(result["time"], 24.6)
        self.assertIsNone(result["utility"])
        self.assertEqual(result["idle"], {"0 C:": 72.5, "1 D:": 33})
        self.assertEqual(result["write"]["0 C:"], 725000)
        query.close()
        query.close()
        self.assertEqual(lib.closed, 1)

    def test_pdh_invalid_samples_never_become_activity(self):
        for status, val in [(1, float("inf")), (0, -1), (42, 24)]:
            self.assertIsNone(pdh.reading(pdh.Value(status, val)))

    @skipUnless(os.name == "nt", "requires the live Windows Performance Data Helper")
    def test_native_windows_query(self):
        query = pdh.Query()
        self.addCleanup(query.close)
        time.sleep(1.1)
        result = query.sample()
        self.assertIsNotNone(result.get("time"))
        self.assertTrue(0 <= result["time"] <= 100)
        self.assertTrue(any(v is not None for v in result.get("idle", {}).values()))


class ComparisonTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = W.QApplication.instance() or W.QApplication([])

    def setUp(self):
        self.widgets = [Metric("Metric", TEAL, i < 2) for i in range(4)]
        self.dialog = Comparison(None, self.widgets)
        self.addCleanup(self.dialog.close)

    def test_small_rates_are_visible_and_zero_is_distinct_from_missing(self):
        rows = summary_rows([
            (30.09, 77.07, 0.72, 4, 12000, 1000, 0),
            (32, 77.1, 0.001, 0, None, 120, 0.25),
        ])
        self.assertEqual(rows[2][1], "0.001")
        self.assertEqual(rows[3][1:5], ("0 B/s", "2 B/s", "0 B/s", "4 B/s"))
        self.assertEqual(rows[4][1], "—")
        self.assertEqual(rows[4][-1], "1")
        self.assertEqual(rows[5][1], "120 bps")
        self.assertEqual(rows[5][4], "1.0 Kbps")
        self.assertEqual(rows[6][1], "0.25 bps")
        self.assertEqual(rows[6][3], "0 bps")

    def test_change_view_without_mixing_sources(self):
        dialog = self.dialog
        for _ in range(35):
            dialog.update_values("09:00:00", sample())
        self.assertEqual(len(dialog.records), 30)
        self.assertEqual([w.value.text() for w in self.widgets], ["12%", "69%", "24%", "8.0 Mbps"])
        dialog.nic.setCurrentIndex(dialog.nic.findData("Wi-Fi"))
        self.assertEqual(len(dialog.records), 30)
        dialog.nic.setCurrentIndex(dialog.nic.findData("Ethernet"))
        self.assertEqual(len(dialog.records), 1)
        self.assertEqual(len(self.widgets[0].graph.values), 35)
        self.assertEqual(len(self.widgets[3].graph.values), 1)
        self.assertEqual(self.widgets[3].value.text(), "500.0 Mbps")
        dialog.disk.setCurrentIndex(dialog.disk.findData("Disk 1"))
        self.assertEqual(self.widgets[2].value.text(), "4%")
        self.assertEqual(dialog.data.model().rows[1][1], "68.90")
        dialog.clear_stats()
        self.assertEqual(len(dialog.records), 0)

    def test_missing_utility_uses_labelled_cpu_time(self):
        from dataclasses import replace

        if self.dialog.cpu.findData("utility") < 0:
            self.dialog.cpu.addItem("Processor utility", "utility")
        self.dialog.cpu.setCurrentIndex(self.dialog.cpu.findData("utility"))
        self.dialog.update_values("09:00:00", replace(sample(), utility=None))
        self.assertEqual(self.widgets[0].value.text(), "12%")
        self.assertEqual(self.widgets[0].unit.text(), "Time")
        self.assertIn("unavailable", self.dialog.source.text())
        self.dialog.update_values("09:00:01", sample())
        self.assertEqual(self.widgets[0].value.text(), "22%")

    def test_missing_device_remains_pinned(self):
        self.dialog.update_values("09:00:00", sample())
        self.dialog.nic.setCurrentIndex(self.dialog.nic.findData("Wi-Fi"))
        new = sample()
        del new.adapters["Wi-Fi"]
        self.dialog.update_values("09:00:01", new)
        self.assertEqual(self.dialog.nic.currentData(), "Wi-Fi")
        self.assertEqual(self.widgets[3].value.text(), "—")
        self.assertEqual(self.dialog.data.model().rows[5][-1], "1")
        self.dialog.update_values("09:00:02", sample())
        self.assertEqual(self.widgets[3].value.text(), "8.0 Mbps")
