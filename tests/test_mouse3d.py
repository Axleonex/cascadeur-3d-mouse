import ctypes as ct
import importlib.util
import math
import runpy
import struct
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts import mouse3d as m


class InstalledCommand(unittest.TestCase):
    def setUp(self):
        self.csc = SimpleNamespace(app=Mock())
        self.app = self.csc.app.get_application.return_value
        self.scene = self.app.current_scene.return_value.domain_scene.return_value
        pyside = Mock()
        pyside.QtGui.QGuiApplication.topLevelWindows.return_value = []
        self.queue = pyside.QtCore.QTimer.singleShot
        self.timer = pyside.QtCore.QTimer.return_value
        self.enterContext(patch.dict(sys.modules, csc=self.csc, PySide6=pyside))
        self.enterContext(patch.object(sys, "platform", "win32"))

    def load_command(self):
        spec = importlib.util.spec_from_file_location("scripts.mouse3d", m.__file__)
        command = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(command)
        command.windows = Mock(return_value=(None, None))
        command.scan = Mock(return_value=[])
        return command

    def test_waits_for_first_scene_and_only_starts_once(self):
        command = self.load_command()
        self.queue.assert_called_once_with(0, command._start_when_ready)
        view = self.app.current_scene.return_value
        self.app.current_scene.side_effect = [None, view]
        command._start_when_ready()
        self.queue.assert_called_with(500, command._start_when_ready)
        command.windows.assert_not_called()
        command._start_when_ready()
        command._start_when_ready()
        self.timer.start.assert_called_once()
        self.scene.warning.assert_called_once()
        command.run(self.scene)
        command._start_when_ready()
        self.assertFalse(hasattr(self.csc, m._KEY))
        self.scene.info.assert_called_once_with("3D Mouse off")

    def test_manual_toggle_wins_before_callback(self):
        command = self.load_command()
        command.run(self.scene)
        command.run(self.scene)
        command._start_when_ready()
        self.timer.start.assert_called_once()
        self.assertFalse(hasattr(self.csc, m._KEY))

    def test_reload_cancels_pending_and_stops_live_reader(self):
        first = self.load_command()
        first.__reload_cleanup__()
        second = self.load_command()
        first._start_when_ready()
        first.windows.assert_not_called()
        second._start_when_ready()
        self.timer.start.assert_called_once()
        second.__reload_cleanup__()
        self.timer.stop.assert_called_once()
        self.assertFalse(hasattr(self.csc, m._KEY))

    def test_active_reader_is_not_toggled_off_on_import(self):
        session = Mock()
        setattr(self.csc, m._KEY, session)
        command = self.load_command()
        command._start_when_ready()
        command.windows.assert_not_called()
        session.stop.assert_not_called()

    def test_scripts_menu_entry(self):
        self.assertEqual(m.__name__, "scripts.mouse3d")
        self.assertEqual(m.name(), "3D Mouse.Toggle navigation")

    def test_scripts_autostart_on_linux_and_macos(self):
        for platform in ("linux", "darwin"):
            with self.subTest(platform=platform), patch.object(sys, "platform", platform):
                self.queue.reset_mock()
                command = self.load_command()
                self.queue.assert_called_once_with(0, command._start_when_ready)
                command.__reload_cleanup__()

    def test_console_and_misplaced_copy_do_not_autostart(self):
        runpy.run_path(m.__file__)
        runpy.run_path(m.__file__, run_name="mouse3d")
        runpy.run_path(m.__file__, run_name="commands.mouse3d")
        self.queue.assert_not_called()


class Inputs(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(sys, "platform", "win32"))

    def test_fine_clock_and_deferred_scan(self):
        pyside, csc = Mock(), Mock()
        gui = pyside.QtGui.QGuiApplication
        gui.applicationState.return_value = pyside.QtCore.Qt.ApplicationActive
        gui.modalWindow.return_value = None
        with (
            patch.dict(sys.modules, PySide6=pyside, csc=csc),
            patch.object(m, "windows", return_value=(None, None)),
            patch.object(m, "apply_motion") as apply,
        ):
            session = m.Session()
            self.assertIs(session.clock, m.time.perf_counter)
            session.clock = Mock(side_effect=[1.007, 1.014, 1.030, 1.600])
            session.last = 1.0
            session.input.refresh = Mock()
            reader = Mock()
            reader.poll.side_effect = [
                [{0: 0.2}, {5: 0.9}, {0: 1.0}],
                [],
                [{0: 0, 5: 0}],
                [],
            ]
            session.input.readers[1] = reader
            session.step()
            session.step()
            self.assertEqual(apply.call_count, 2)
            self.assertEqual(apply.call_args.args[1][0], 1)
            self.assertGreater(apply.call_args.args[1][4], 0.8)
            self.assertAlmostEqual(apply.call_args.args[2], 0.007)
            session.step()
            session.input.refresh.assert_not_called()
            self.assertEqual(apply.call_count, 2)
            session.last = 1.584
            session.step()
            session.input.refresh.assert_called_once_with(1.600)

    def test_smoothing_releases_and_reverses_immediately(self):
        motion = m.Motion()

        def x(v):
            return motion.velocity([v, 0, 0, 0, 0, 0], 0.016)[0]

        self.assertEqual(x(1), 1)
        self.assertTrue(0.5 < x(0.5) < 1)
        self.assertEqual(x(-1), -1)
        self.assertEqual(x(0.01), 0)
        self.assertEqual(x(1), 1)
        motion.clear()
        self.assertFalse(any(motion.filtered))
        with patch.object(m, "SMOOTH_SECONDS", 0):
            self.assertEqual(x(1), 1)
            self.assertLess(x(0.5), 0.5)

    def test_smoothing_independent_of_frame_rate(self):
        def simulate(n):
            motion = m.Motion()
            motion.velocity([1] * 6, 0.01)
            for _ in range(n):
                velocity = motion.velocity([0.4] * 6, 0.032 / n)
            return velocity[0]

        self.assertAlmostEqual(simulate(1), simulate(4))

    def test_start_stop_session(self):
        csc, scene, pyside = SimpleNamespace(), Mock(), Mock()
        pyside.QtGui.QGuiApplication.topLevelWindows.return_value = []
        qt = pyside.QtCore
        with (
            patch.dict(sys.modules, csc=csc, PySide6=pyside),
            patch.object(m, "windows", return_value=(None, None)),
            patch.object(m, "scan", return_value=[]),
            patch.object(sys, "platform", "win32"),
        ):
            m.run(scene)
            self.assertTrue(hasattr(csc, m._KEY))
            qt.QTimer.return_value.start.assert_called_once_with(16)
            m.run(scene)
            self.assertFalse(hasattr(csc, m._KEY))
            qt.QTimer.return_value.stop.assert_called_once()
            qt.QCoreApplication.instance.return_value.aboutToQuit.disconnect.assert_called_once()

    def test_background_motion_is_discarded(self):
        pyside, csc = Mock(), Mock()
        with (
            patch.dict(sys.modules, PySide6=pyside, csc=csc),
            patch.object(m, "windows", return_value=(None, None)),
        ):
            session = m.Session()
            session.input.next_scan = math.inf
            session.input.readers[1] = Mock()
            session.input.readers[1].poll.return_value = [{0: 1}]
            session.input.motion.update(1, {0: 1}, session.clock())
            session.step()
            self.assertFalse(any(session.input.motion.read(session.clock())))
            csc.app.get_application.assert_not_called()

    def test_nonblocking_reader(self):
        win = Mock()
        op = Mock()
        win.ReadFile.return_value = (op, 997)
        op.GetOverlappedResult.side_effect = [(0, 996), (7, 0), (0, 996), (0, 995)]
        op.getbuffer.return_value = struct.pack("<B3h", 1, 175, 0, -350)
        reader = m.Reader.__new__(m.Reader)
        reader.handle, reader.size, reader.operation = 100, 7, None
        reader.decode = lambda data: m.space_report(data, True)
        with patch.dict(sys.modules, _winapi=win):
            self.assertEqual(list(reader.poll()), [])
            self.assertEqual(list(reader.poll()), [{0: 0.5, 1: 0, 2: -1}])
            reader.close()
            reader.close()
        op.cancel.assert_called_once()
        win.CloseHandle.assert_called_once_with(100)

    def test_remove_source_stops_motion(self):
        with patch.object(m, "windows", return_value=(None, None)):
            devices = m.ControllerInput()
        reader = Mock()
        devices.readers[1] = reader
        devices.motion.update(1, {4: 1}, 0)
        devices.remove(1)
        reader.close.assert_called_once()
        self.assertFalse(any(devices.motion.read(0.01)))

    def test_reconnect_after_device_disappears(self):
        with (
            patch.object(m, "windows", return_value=(None, None)),
            patch.object(m, "scan") as scan,
            patch.object(m, "Reader") as open_reader,
        ):
            devices = m.ControllerInput()
            scan.side_effect = [
                [(10, "original", Mock(), 7)],
                [],
                [(11, "new", Mock(), 7)],
            ]
            devices.refresh(0)
            devices.motion.update(10, {0: 1}, 0)
            devices.refresh(2)
            self.assertFalse(devices.readers)
            self.assertIsNone(devices.motion.source)
            open_reader.return_value.close.assert_called_once()
            devices.refresh(4)
            self.assertEqual(list(devices.readers), [11])

    def test_space_reports(self):
        packet = struct.pack("<B6h", 1, 350, -350, 0, 175, -175, 350)
        self.assertEqual(
            m.space_report(packet, False), {0: 1, 1: -1, 2: 0, 3: 0.5, 4: -0.5, 5: 1}
        )
        self.assertEqual(m.space_report(packet, True), {0: 1, 1: -1, 2: 0})
        self.assertEqual(
            m.space_report(b"\x02" + packet[7:], True), {3: 0.5, 4: -0.5, 5: 1}
        )

    def test_buttons_and_invalid_reports(self):
        for raw in (b"", b"\x03" + bytes(12), b"\x01\x02", b"\x05" + bytes(6)):
            self.assertEqual(m.space_report(raw, True), {})
        self.assertEqual(m.space_report(b"\x01" + bytes(6), False), {})

    def test_split_timeout_and_source_isolation(self):
        motion = m.Motion()
        motion.update(1, {1: 1}, 0)
        motion.update(1, {5: -1}, 0.1)
        motion.update(2, {1: -0.5}, 0.11)
        self.assertEqual(motion.read(0.12), [0, 1, 0, 0, 0, -1])
        self.assertEqual(motion.read(0.16), [0, 0, 0, 0, 0, -1])
        self.assertFalse(any(motion.read(0.3)))
        motion.update(2, {1: -0.5}, 0.31)
        self.assertEqual(motion.read(0.32)[1], -0.5)

    def test_hid_ranges(self):
        self.assertEqual(m.normalize(0xFF00, 16, -512, 512), -0.5)
        self.assertEqual(m.normalize(0x800, 12, -2048, 2047), -1)
        self.assertEqual(m.normalize(65535, 16, 0, 65535), 1)
        self.assertAlmostEqual(m.normalize(128, 8, 0, 255), 0, delta=0.005)
        self.assertEqual(m.normalize(500, 16, -100, 100), 0)

    def test_descriptor_range_and_report_selection(self):
        user, hid = Mock(), Mock()
        user.GetRawInputDeviceInfoW.return_value = 0

        def caps(prep, info):
            caps = ct.cast(info, ct.POINTER(m.HidCaps)).contents
            caps.input_values = 1
            caps.input_size = 10
            return 0x110000

        def values(_, array, count, prep):
            array[0] = m.ValueCap(
                page=1,
                report=7,
                bits=12,
                is_range=1,
                first=0x30,
                last=0x35,
                low=-2048,
                high=2047,
            )
            return 0x110000

        def read(_, page, link, usage, raw, prep, data, size):
            ct.cast(raw, ct.POINTER(m.U32))[0] = 0xC00 if usage == 0x35 else 0
            return 0x110000

        hid.HidP_GetCaps.side_effect = caps
        hid.HidP_GetValueCaps.side_effect = values
        hid.HidP_GetUsageValue.side_effect = read
        axes, decode, size = m.descriptors(user, hid, 12)
        self.assertEqual(size, 10)
        self.assertEqual(len(axes), 6)
        self.assertEqual(decode(b"\x07" + bytes(9))[5], -0.5)
        self.assertEqual(decode(b"\x02" + bytes(9)), {})

    def test_dead_zone_and_map(self):
        self.assertFalse(any(m.controls([0.05] * 6)))
        self.assertEqual(m.controls([2, 1, -1, 1, -1, -1]), (1, 1, -1, -1, -1))
        with patch.object(m, "AXES", (0, 0, 0, 0, -5)):
            self.assertEqual(m.controls([0, 0, 0, 0, -1, 0]), (0, 0, 0, 0, 1))

    def test_joystick_requires_opt_in(self):
        user = Mock()

        def identify(handle, command, info, size):
            device = ct.cast(info, ct.POINTER(m.DeviceInfo)).contents
            device.kind, device.vendor, device.product = 2, 123, 456
            device.page, device.usage = 1, 4
            return 32

        user.GetRawInputDeviceInfoW.side_effect = identify
        self.assertIsNone(m.identify(user, None, 1)[1])
        with (
            patch.object(m, "DEVICE", (123, 456)),
            patch.object(m, "descriptors", return_value=({0, 1, 2}, "decoder", 7)),
        ):
            self.assertEqual(m.identify(user, None, 1)[1], "decoder")


class ControllerErrors(unittest.TestCase):
    def setUp(self):
        self.warn = Mock()
        with patch.object(m, "input_backend", return_value=(Mock(), Mock())):
            self.devices = m.ControllerInput(self.warn)

    def test_bad_settings_fail_before_opening_handles(self):
        for option, value in [
            ("DEAD_ZONE", 1),
            ("SMOOTH_SECONDS", -1),
            ("AXES", (1, 2, 3, 4, 7)),
        ]:
            with (
                self.subTest(option=option),
                patch.object(m, option, value),
                self.assertRaisesRegex(ValueError, option),
            ):
                m.validate_settings()

    def test_scan_failure_preserves_open_device_and_warns_once(self):
        reader = Mock()
        self.devices.readers[1] = reader
        with patch.object(self.devices, "scan", side_effect=OSError("device list changed")):
            self.devices.refresh(0)
            self.devices.refresh(2)
        self.warn.assert_called_once()
        self.assertIn("device list changed", self.warn.call_args.args[0])
        reader.close.assert_not_called()
        self.assertIs(self.devices.readers[1], reader)

    def test_failed_open_is_retried_without_repeating_warnings(self):
        reader = Mock()
        reader.poll.return_value = [{0: 1}]
        with (
            patch.object(self.devices, "scan", return_value=[(1, "Pro", Mock(), 7)]),
            patch.object(
                self.devices, "open_reader", side_effect=[OSError("busy"), OSError("busy"), reader]
            ),
        ):
            self.devices.refresh(0)
            self.devices.refresh(2)
            self.devices.refresh(4)
        self.warn.assert_called_once()
        self.assertIn("Pro", self.warn.call_args.args[0])
        self.assertEqual(self.devices.sample(4.01, 0.01, True)[0], 1)
        self.assertIsNone(self.devices.last_warning)

    def test_read_error_releases_motion_and_keeps_other_devices(self):
        broken, working = Mock(label="Pro"), Mock(label="Compact")
        broken.poll.side_effect = OSError("unplugged")
        working.poll.return_value = [{1: 1}]
        self.devices.readers = {1: broken, 2: working}
        self.devices.motion.update(1, {0: 1}, 0)
        velocity = self.devices.sample(0.016, 0.016, True)
        self.assertEqual(velocity, (0, 0, -1, 0, 0))
        self.assertEqual(list(self.devices.readers), [2])
        broken.close.assert_called_once()
        self.assertIn("unplugged", self.warn.call_args.args[0])

    def test_failed_close_does_not_abandon_remaining_handles(self):
        broken, working = Mock(label="Pro"), Mock()
        broken.close.side_effect = OSError("close failed")
        self.devices.readers = {1: broken, 2: working}
        self.devices.close()
        self.warn.assert_called_once()
        working.close.assert_called_once()
        self.assertFalse(self.devices.readers)

    def test_axis_error_includes_name_and_status(self):
        hid = Mock()
        hid.HidP_GetUsageValue.return_value = -1
        axes = {3: m.ValueCap(report=1, link=0)}
        with self.assertRaisesRegex(OSError, "Rx.*0xffffffff"):
            m.hid_report(hid, None, axes, b"\x01")

    def test_windows_abi_sizes_and_offsets(self):
        self.assertEqual(ct.sizeof(m.DeviceInfo), 32)
        self.assertEqual(m.DeviceInfo.usage.offset, 22)
        self.assertEqual(ct.sizeof(m.HidCaps), 64)
        self.assertEqual(m.HidCaps.input_values.offset, 48)
        self.assertEqual(ct.sizeof(m.ValueCap), 72)

    def test_report_layout_overrides_device_default(self):
        split = {i: m.ValueCap(report=1 if i < 3 else 2) for i in range(6)}
        combined = {i: m.ValueCap(report=1) for i in range(6)}
        self.assertTrue(m.space_layout((0x256F, 0xC633), split, 7))
        self.assertFalse(m.space_layout((0x046D, 0xC62B), combined, 13))
        self.assertIsNone(m.space_layout((0x046D, 0xC62B), split, 6))
        self.assertIsNone(m.space_layout((0, 0), combined, 13))


class PortableHid(unittest.TestCase):
    def setUp(self):
        self.lib = Mock()
        self.lib.hid_init.return_value = 0
        self.enterContext(patch.object(m, "load_hidapi", return_value=self.lib))

    def test_empty_enumeration_and_real_scan_failure(self):
        self.lib.hid_enumerate.return_value = None
        self.lib.hid_error.side_effect = [
            "Success", "No HID devices found in the system.", "udev unavailable"
        ]
        with patch.object(sys, "platform", "linux"):
            scan, _ = m.input_backend()
        self.assertEqual(list(scan()), [])
        self.assertEqual(list(scan()), [])
        with self.assertRaisesRegex(OSError, "udev unavailable"):
            list(scan())

    def test_linux_discovers_only_eligible_interfaces(self):
        split = m.HidDeviceInfo(b"mouse", 0x046D, 0xC62B, usage_page=1, usage=8)
        combined = m.HidDeviceInfo(b"compact", 0x256F, 0xC633, usage_page=1, usage=8)
        keyboard = m.HidDeviceInfo(b"keys", 0x046D, 0xC62B, usage_page=1, usage=6)
        unknown = m.HidDeviceInfo(b"other", 0x1234, 1, usage_page=1, usage=8)
        split.next = ct.pointer(combined)
        combined.next = ct.pointer(keyboard)
        keyboard.next = ct.pointer(unknown)
        entries = ct.pointer(split)
        self.lib.hid_enumerate.return_value = entries
        with patch.object(sys, "platform", "linux"):
            scan, _ = m.input_backend()
            devices = {path: (label, decode) for path, label, decode, _ in scan()}
            self.assertEqual(set(devices), {b"mouse", b"compact", b"other"})
            self.lib.hid_free_enumeration.assert_called_once_with(entries)
            self.assertIsNone(devices[b"other"][1])
            self.assertEqual(devices[b"mouse"][1](struct.pack("<B3h", 2, 350, 0, 0))[3], 1)
            self.assertEqual(devices[b"compact"][1](struct.pack("<B6h", 1, 0, 0, 0, 350, 0, 0))[3], 1)
            with patch.object(m, "DEVICE", (0x046D, 0xC62B)):
                self.assertEqual([row[0] for row in scan()], [b"mouse"])

    def test_macos_open_restores_shared_setting_and_reads_without_waiting(self):
        self.lib.hid_darwin_get_open_exclusive.return_value = 1
        self.lib.hid_open_path.return_value = 7
        with patch.object(sys, "platform", "darwin"):
            _, open_reader = m.input_backend()
        reader = open_reader(b"mouse", "Pro", lambda data: m.space_report(data, True), 64)
        self.assertEqual(
            [call.args for call in self.lib.hid_darwin_set_open_exclusive.call_args_list],
            [(0,), (1,)],
        )
        packet = struct.pack("<B3h", 1, 175, -350, 0)

        self.lib.hid_read_timeout.side_effect = [len(packet), 0, -1]
        ct.memmove(reader.buffer, packet, len(packet))
        self.assertEqual(list(reader.poll()), [{0: 0.5, 1: -1, 2: 0}])
        self.lib.hid_read_timeout.assert_called_with(7, reader.buffer, 64, 0)
        self.lib.hid_error.return_value = "unplugged"
        with self.assertRaisesRegex(OSError, "unplugged"):
            list(reader.poll())
        reader.close()
        reader.close()
        self.lib.hid_close.assert_called_once_with(7)


class FrameTiming(unittest.TestCase):
    def setUp(self):
        self.qt = Mock()
        self.gui = self.qt.QtGui.QGuiApplication
        self.gui.applicationState.return_value = self.qt.QtCore.Qt.ApplicationActive
        self.gui.modalWindow.return_value = None
        self.enterContext(patch.dict(sys.modules, csc=Mock(), PySide6=self.qt))
        self.enterContext(patch.object(m, "input_backend", return_value=(Mock(), Mock())))
        self.apply = self.enterContext(patch.object(m, "apply_motion"))
        self.session = m.Session()
        self.session.frame_connection = Mock()
        self.session.timer = Mock()
        self.session.last = 0.0
        self.session.input.next_scan = math.inf
        self.reader = Mock()
        self.reader.poll.return_value = [{5: 0.4}]
        self.session.input.readers[1] = self.reader

    def test_timer_does_not_double_step_and_recovers_if_frames_stop(self):
        session = self.session
        session.clock = lambda: 0.016
        session.on_frame()
        self.apply.assert_not_called()
        session.on_timer()
        session.clock = lambda: 0.032
        session.on_timer()
        self.assertEqual(self.apply.call_count, 1)
        session.on_frame()
        self.assertEqual(self.apply.call_count, 2)
        session.clock = lambda: 0.095
        session.on_timer()
        self.assertEqual(self.apply.call_count, 3)
        self.assertLessEqual(self.apply.call_args.args[2], m.MAX_STEP)

    def test_frame_pacing_reduces_variation_and_preserves_speed(self):
        intervals = [0.016] + [0.010, 0.022] * 90
        steps = [self.session.camera_step(dt) for dt in intervals]
        self.assertLess(max(steps) - min(steps), 0.003)
        self.assertAlmostEqual(sum(steps), sum(intervals), delta=0.004)
        self.session.frame_connection = None
        self.assertEqual(self.session.camera_step(0.012), 0.012)
        self.assertIsNone(self.session.frame_dt)

    def test_recovery_does_not_replay_a_stall_or_double_the_next_step(self):
        step = self.session.camera_step
        self.assertAlmostEqual(step(0.016), 0.016)
        self.assertAlmostEqual(step(0.120), 0.016)
        self.assertAlmostEqual(step(0.001), 0.001)
        self.assertLessEqual(step(0.016), 0.016)

    def test_release_and_focus_loss_reset_frame_timing(self):
        session = self.session
        session.clock = Mock(side_effect=[0.016, 0.032, 0.048, 0.064])
        session.on_timer()
        self.reader.poll.return_value = [{5: 0}]
        session.on_frame()
        self.assertIsNone(session.frame_dt)
        self.reader.poll.return_value = [{5: 1}]
        session.on_timer()
        self.gui.applicationState.return_value = None
        session.on_frame()
        self.assertIsNone(session.frame_dt)
        self.assertEqual(self.apply.call_count, 2)

    def test_frame_connection_uses_main_window_and_disconnects_on_stop(self):
        class Window:
            def __init__(self, name):
                self.objectName = lambda: name
                self.afterAnimating = Mock()

        self.qt.QtQuick.QQuickWindow = Window
        dock, main = Window("PythonConsole"), Window("MainWindow")
        self.gui.topLevelWindows.return_value = [dock, main]
        session = self.session
        session.input.refresh = Mock()
        session.start()
        dock.afterAnimating.connect.assert_not_called()
        main.afterAnimating.connect.assert_called_once_with(
            session.on_frame, self.qt.QtCore.Qt.QueuedConnection
        )
        session.stop()
        session.stop()
        self.qt.QtCore.QObject.disconnect.assert_called_once_with(
            main.afterAnimating.connect.return_value
        )
        session.on_frame()
        self.apply.assert_not_called()


class Camera(unittest.TestCase):
    def setUp(self):
        self.camera = SimpleNamespace(position=[0, 0, 10], target=[0, 0, 0], type=42)

    def test_orbit(self):
        for _ in range(200):
            m.move_camera(self.camera, (0, 0, 0, 1, 1), 0.016)
        self.assertAlmostEqual(
            math.dist(self.camera.position, self.camera.target), 10, places=4
        )
        self.assertLess(self.camera.position[1], 10)
        self.assertEqual(self.camera.type, 42)

    def test_pan(self):
        m.move_camera(self.camera, (1, 1, 0, 0, 0), 0.02)
        self.assertGreater(self.camera.target[1], 0)
        self.assertEqual(list(self.camera.position - self.camera.target), [0, 0, 10])

    def test_delayed_frame_limits_jump(self):
        m.move_camera(self.camera, (1, 0, 0, 0, 0), 0.12)
        self.assertAlmostEqual(
            self.camera.target[0], 10 * m.MAX_STEP * m.PAN_SPEED, places=6
        )

    def test_pan_at_pole_is_finite(self):
        self.camera.position = [0, 10, 0]
        m.move_camera(self.camera, (1, 1, 0, 0, 0), 0.016)
        self.assertAlmostEqual(math.dist(self.camera.position, self.camera.target), 10)
        self.assertTrue(all(map(math.isfinite, self.camera.target)))

    def test_zoom(self):
        m.move_camera(self.camera, (0, 0, 1, 0, 0), 0.02)
        self.assertLess(self.camera.position[2], 10)
        m.move_camera(self.camera, (0, 0, -1, 0, 0), 0.02)
        self.assertAlmostEqual(self.camera.position[2], 10, places=5)

    def test_stationary(self):
        self.assertFalse(m.move_camera(self.camera, (0,) * 5, 0.02))
        self.camera.position = self.camera.target
        self.assertFalse(m.move_camera(self.camera, (1,) * 5, 0.02))

    def test_custom_camera_untouched(self):
        view, csc = Mock(), Mock()
        utils = csc.view.camera_utils
        utils.get_cameras.return_value = [Mock()]
        utils.is_camera_active.return_value = True
        with patch.dict(sys.modules, csc=csc):
            m.apply_motion(view, (1,) * 5, 0.02)
        view.active_viewport.return_value.domain_viewport.assert_not_called()


if __name__ == "__main__":
    unittest.main()
