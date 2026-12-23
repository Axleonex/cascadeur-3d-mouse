"""Navigate Cascadeur's viewport, or list HID controllers with desktop Python.

Keep the module self-contained so it can be copied into Cascadeur's
python/scripts folder. Only the viewport and session code need Cascadeur or Qt.
"""

# MIT License
#
# Copyright (c) 2026 Axleonex
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

import ctypes as ct
import logging
import math
import struct
import sys
import time
from functools import partial

# Start with the first scene when Cascadeur loads this installed command.
AUTO_START = True
# Optional device lock, e.g. (0x256F, 0xC635). Required for joysticks/gamepads.
DEVICE = None
# Signed, one-based HID axes X Y Z Rx Ry Rz. 0 disables a control.
# Pan right, pan up, zoom in, pitch, yaw. Try 5 instead of 6 for another twist axis.
AXES = (1, -3, -2, -4, 6)
DEAD_ZONE = 0.06
PAN_SPEED = 0.85
ZOOM_SPEED = 1.6
ORBIT_SPEED = 1.9
STALE_SECONDS = 0.15
# Light velocity filtering while moving. A centered or expired axis stops immediately.
SMOOTH_SECONDS = 0.028
MAX_STEP = 0.032
DEBUG = False
SUPPORTED_PLATFORMS = ("win32", "linux", "darwin")

# Timing and camera limits. All durations except the Qt interval are in seconds.
TIMER_MS = 16
FRAME_TIMEOUT = 0.045
FRAME_WEIGHT = 0.18
SCAN_INTERVAL = 2.0
IDLE_BEFORE_SCAN = 0.5
MAX_FRAME_GAP = 0.25
DEBUG_INTERVAL = 0.4
MIN_DISTANCE = 0.01
MAX_DISTANCE = 1e7
MAX_ELEVATION = math.radians(89.8)
AXIS_NAMES = ("X", "Y", "Z", "Rx", "Ry", "Rz")
_KEY = "_cascadeur_3d_mouse_session"
_PENDING = "_cascadeur_3d_mouse_startup"
logger = logging.getLogger(__name__)


def name():
    return "3D Mouse.Toggle navigation"


def description():
    return "Start or stop 3D mouse navigation in the active viewport."


def validate_settings():
    if len(AXES) != 5 or any(
        type(i) is not int or abs(i) > len(AXIS_NAMES) for i in AXES
    ):
        raise ValueError("AXES needs five integer mappings from -6 to 6.")
    if not 0 <= DEAD_ZONE < 1:
        raise ValueError("DEAD_ZONE must be at least 0 and less than 1.")
    if not math.isfinite(SMOOTH_SECONDS) or SMOOTH_SECONDS < 0:
        raise ValueError("SMOOTH_SECONDS must be finite and nonnegative.")


def mapped_axis(values, index):
    if not index:
        return 0.0
    value = values[abs(index) - 1]
    if index < 0:
        value = -value
    magnitude = min(abs(value), 1.0)
    if magnitude <= DEAD_ZONE:
        return 0.0
    return math.copysign((magnitude - DEAD_ZONE) / (1 - DEAD_ZONE), value)


def controls(values):
    """Map the six device axes to pan, zoom and orbit velocities."""
    return tuple(mapped_axis(values, index) for index in AXES)


def zoom_distance(radius, zoom, dt):
    """Limit zoom without snapping a camera that already lies outside the limits."""
    distance = radius * math.exp(-zoom * ZOOM_SPEED * dt)
    near = min(MIN_DISTANCE, radius)
    far = max(MAX_DISTANCE, radius)
    return max(near, min(far, distance))


def move_camera(camera, motion, dt):
    """Integrate velocity in camera space. Preserve the projection and orbit pivot."""
    import numpy as np

    x, y, zoom, pitch, yaw = motion
    if not any(motion) or dt <= 0:
        return False
    dt = min(dt, MAX_STEP)
    # Small scalar operations avoid allocating intermediate NumPy vectors per tick.
    tx, ty, tz = map(float, camera.target)
    px, py, pz = map(float, camera.position)
    dx, dy, dz = px - tx, py - ty, pz - tz
    horizontal = math.hypot(dx, dz)
    radius = math.hypot(horizontal, dy)
    if not math.isfinite(radius) or radius < 1e-6:
        return False
    if x or y:
        sin_az, cos_az = (
            (dx / horizontal, dz / horizontal) if horizontal else (0.0, 1.0)
        )
        scale = PAN_SPEED * dt
        tx += (x * radius * cos_az - y * dy * sin_az) * scale
        ty += y * horizontal * scale
        tz -= (x * radius * sin_az + y * dy * cos_az) * scale
    distance = zoom_distance(radius, zoom, dt) if zoom else radius
    if yaw or pitch:
        azimuth = math.atan2(dx, dz) + yaw * ORBIT_SPEED * dt
        elevation = math.atan2(dy, horizontal) + pitch * ORBIT_SPEED * dt
        elevation = min(MAX_ELEVATION, max(-MAX_ELEVATION, elevation))
        projected = distance * math.cos(elevation)
        dx = projected * math.sin(azimuth)
        dy = distance * math.sin(elevation)
        dz = projected * math.cos(azimuth)
    elif zoom:
        ratio = distance / radius
        dx, dy, dz = dx * ratio, dy * ratio, dz * ratio
    camera.target = np.array((tx, ty, tz), dtype=np.float32)
    camera.position = np.array((tx + dx, ty + dy, tz + dz), dtype=np.float32)
    return True


class Motion:
    """Merge split input reports. Release stale axes independently on lost input."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.source = None
        self.axes = [(0.0, -math.inf)] * len(AXIS_NAMES)
        self.filtered = (0.0,) * len(AXES)

    def update(self, source, values, now):
        if not values:
            return
        if source != self.source:
            if any(controls(self.read(now))):
                return
            self.clear()
            self.source = source
        for i, value in values.items():
            self.axes[i] = (value, now)

    def read(self, now):
        return [v if now - t < STALE_SECONDS else 0.0 for v, t in self.axes]

    def velocity(self, values, dt):
        requested = controls(values)
        if SMOOTH_SECONDS <= 0 or not any(requested):
            self.filtered = requested
        else:
            alpha = -math.expm1(-dt / SMOOTH_SECONDS)
            # Never coast on release or keep moving in the wrong direction.
            self.filtered = tuple(
                prev + alpha * (v - prev) if prev * v > 0 else v
                for prev, v in zip(self.filtered, requested)
            )
        return self.filtered


# SpaceMouse reports use signed 16-bit values and a leading report ID.
TRANSLATION_REPORT = 1
ROTATION_REPORT = 2
SPACE_SCALE = 350.0
SPLIT_PACKET = struct.Struct("<3h")
COMBINED_PACKET = struct.Struct("<6h")


def space_report(data, split):
    """SpaceMouse signed little-endian XYZ/RxRyRz, ignoring button/LED reports."""
    packet = SPLIT_PACKET if split else COMBINED_PACKET
    if len(data) < 1 + packet.size:
        return {}
    if data[0] == TRANSLATION_REPORT:
        start = 0
    elif split and data[0] == ROTATION_REPORT:
        start = 3
    else:
        return {}
    values = packet.unpack_from(data, 1)
    return {i: v / SPACE_SCALE for i, v in enumerate(values, start)}


def normalize(raw, bits, low, high):
    """HidP_GetUsageValue returns unsigned bits even for signed report fields."""
    value = raw & ((1 << bits) - 1)
    if low < 0 and value & (1 << (bits - 1)):
        value -= 1 << bits
    if not low <= value <= high or high <= low:
        return 0.0
    center = 0 if low < 0 < high else (low + high) / 2
    return (value - center) / (high - center if value >= center else center - low)


# Windows Raw Input enumeration and HID parser. No device writes.
U16, U32, PTR = ct.c_uint16, ct.c_uint32, ct.c_void_p
RIM_TYPEHID = 2
RIDI_PREPARSEDDATA = 0x20000005
RIDI_DEVICENAME = 0x20000007
RIDI_DEVICEINFO = 0x2000000B
HIDP_STATUS_SUCCESS = 0x110000
HID_INPUT = 0
GENERIC_DESKTOP = 1
JOYSTICK, GAMEPAD, MULTI_AXIS = 4, 5, 8
USAGE_X, USAGE_RZ = 0x30, 0x35
FILE_SHARE_READ_WRITE = 0x03
ERROR_IO_INCOMPLETE = 996
ERROR_DEVICE_NOT_CONNECTED = 1167
ERROR_NOT_FOUND = 1168
MAX_REPORTS_PER_TICK = 64


class DeviceEntry(ct.Structure):
    _fields_ = [("handle", PTR), ("kind", U32)]


class DeviceInfo(ct.Structure):
    """RID_DEVICE_INFO with its 24-byte union represented by the HID fields."""

    _fields_ = [
        ("size", U32),
        ("kind", U32),
        ("vendor", U32),
        ("product", U32),
        ("version", U32),
        ("page", U16),
        ("usage", U16),
        ("padding", U32 * 2),
    ]


class HidCaps(ct.Structure):
    """HIDP_CAPS. Only input report length and input value count are needed."""

    _fields_ = [
        ("usage", U16),
        ("page", U16),
        ("input_size", U16),
        ("output_size", U16),
        ("feature_size", U16),
        ("reserved", U16 * 17),
        ("links", U16),
        ("input_buttons", U16),
        ("input_values", U16),
        ("remaining_counts", U16 * 7),
    ]


class ValueCap(ct.Structure):
    # HIDP_VALUE_CAPS (hidpi.h). The final union starts with Usage or UsageMin.
    _fields_ = [
        ("page", U16),
        ("report", ct.c_ubyte),
        ("alias", ct.c_ubyte),
        ("field", U16),
        ("link", U16),
        ("link_usage", U16),
        ("link_page", U16),
        ("is_range", ct.c_ubyte),
        ("flags", ct.c_ubyte * 5),
        ("bits", U16),
        ("count", U16),
        ("reserved", U16 * 5),
        ("units_exp", U32),
        ("units", U32),
        ("low", ct.c_int32),
        ("high", ct.c_int32),
        ("physical", ct.c_int32 * 2),
        ("first", U16),
        ("last", U16),
        ("unused", U16 * 6),
    ]


def checked(result):
    if result == -1:
        raise ct.WinError(ct.get_last_error())
    return result


def windows():
    user = ct.WinDLL("user32", use_last_error=True)
    hid = ct.WinDLL("hid", use_last_error=True)
    user.GetRawInputDeviceList.argtypes = [PTR, PTR, U32]
    user.GetRawInputDeviceInfoW.argtypes = [PTR, U32, PTR, PTR]
    hid.HidP_GetCaps.argtypes = [PTR, PTR]
    hid.HidP_GetValueCaps.argtypes = [ct.c_int, PTR, PTR, PTR]
    hid.HidP_GetUsageValue.argtypes = [ct.c_int, U16, U16, U16, PTR, PTR, PTR, U32]
    return user, hid


def device_entries(user):
    function = user.GetRawInputDeviceList
    count = U32()
    entry_size = ct.sizeof(DeviceEntry)
    checked(function(None, ct.byref(count), entry_size))
    if not count.value:
        return []
    items = (DeviceEntry * count.value)()
    size = checked(function(items, ct.byref(count), entry_size))
    return items[:size]


def device_buffer(user, handle, request, allocate):
    """Query the Windows buffer size before reading a device path or descriptor."""
    info = user.GetRawInputDeviceInfoW
    size = U32()
    checked(info(handle, request, None, ct.byref(size)))
    buffer = allocate(size.value)
    checked(info(handle, request, buffer, ct.byref(size)))
    return buffer


def check_hid(status, operation):
    if status != HIDP_STATUS_SUCCESS:
        raise OSError(f"{operation} failed (HID status {status & 0xFFFFFFFF:#010x})")


def axis_capabilities(values):
    axes = {}
    for cap in values:
        if (
            cap.page != GENERIC_DESKTOP
            or not 1 <= cap.bits <= 32
            or cap.high <= cap.low
        ):
            continue
        last = cap.last if cap.is_range else cap.first
        for usage in range(max(USAGE_X, cap.first), min(USAGE_RZ, last) + 1):
            axes[usage - USAGE_X] = cap
    return axes


def hid_report(hid, prep, axes, data):
    """Decode only axes belonging to the current report ID."""
    result = {}
    for index, cap in axes.items():
        if not data or cap.report != data[0]:
            continue
        raw = U32()
        status = hid.HidP_GetUsageValue(
            HID_INPUT,
            GENERIC_DESKTOP,
            cap.link,
            USAGE_X + index,
            ct.byref(raw),
            prep,
            data,
            len(data),
        )
        check_hid(status, f"Reading {AXIS_NAMES[index]}")
        result[index] = normalize(raw.value, cap.bits, cap.low, cap.high)
    return result


def descriptors(user, hid, handle):
    prep = device_buffer(user, handle, RIDI_PREPARSEDDATA, ct.create_string_buffer)
    caps = HidCaps()
    check_hid(hid.HidP_GetCaps(prep, ct.byref(caps)), "Reading HID capabilities")
    length = U16(caps.input_values)
    values = (ValueCap * length.value)()
    if length.value:
        status = hid.HidP_GetValueCaps(HID_INPUT, values, ct.byref(length), prep)
        check_hid(status, "Reading HID axes")
    axes = axis_capabilities(values[: length.value])
    return axes, partial(hid_report, hid, prep, axes), caps.input_size


SPLIT = {(0x046D, p) for p in (0xC625, 0xC626, 0xC627, 0xC628, 0xC629, 0xC62B)}
SPLIT.update({(0x256F, 0xC635), (0x256F, 0xC641)})
COMBINED = {(0x256F, p) for p in (0xC62E, 0xC632, 0xC633, 0xC638, 0xC63A, 0xC652)}


def space_layout(device, axes, size):
    """Prefer the actual report layout when emulators reuse a known device ID."""
    if device not in SPLIT and device not in COMBINED:
        return None
    split = device in SPLIT
    if len(axes) == len(AXIS_NAMES):
        ids = [axes[i].report for i in range(len(AXIS_NAMES))]
        if ids == [TRANSLATION_REPORT] * 3 + [ROTATION_REPORT] * 3:
            split = True
        elif ids == [TRANSLATION_REPORT] * 6 and size > COMBINED_PACKET.size:
            split = False
    packet = SPLIT_PACKET if split else COMBINED_PACKET
    return split if size >= 1 + packet.size else None


def identify(user, hid, handle):
    info = DeviceInfo()
    size = U32(ct.sizeof(info))
    info.size = size.value
    checked(
        user.GetRawInputDeviceInfoW(
            handle, RIDI_DEVICEINFO, ct.byref(info), ct.byref(size)
        )
    )
    if info.kind != RIM_TYPEHID or info.page != GENERIC_DESKTOP:
        return "", None, 0
    if info.usage not in (JOYSTICK, GAMEPAD, MULTI_AXIS):
        return "", None, 0
    device = (info.vendor, info.product)
    label = f"{info.vendor:04X}:{info.product:04X}"
    if DEVICE is not None and device != DEVICE:
        return label + " excluded by DEVICE", None, 0
    if info.usage != MULTI_AXIS and DEVICE is None:
        return label + " joystick/gamepad (set DEVICE to opt in)", None, 0
    axes, decode, size = descriptors(user, hid, handle)
    split = space_layout(device, axes, size)
    if split is not None:
        layout = "split" if split else "combined"
        return f"{label} {layout}", partial(space_report, split=split), size
    label += " HID " + " ".join(AXIS_NAMES[i] for i in sorted(axes))
    if len(axes) < 3:
        return label + " (too few standard axes)", None, 0
    return label, decode, size


def scan(user, hid, warn=logger.warning):
    for entry in device_entries(user):
        if entry.kind != RIM_TYPEHID:
            continue
        try:
            label, decoder, size = identify(user, hid, entry.handle)
        except OSError as error:
            warn(f"Cannot identify HID device {entry.handle}: {error}")
            continue
        if label:
            yield entry.handle, label, decoder, size


class Reader:
    """One shared, read-only Windows HID handle with one pending nonblocking read."""

    def __init__(self, user, source, label, decode, size):
        import _winapi as win

        path = device_buffer(user, source, RIDI_DEVICENAME, ct.create_unicode_buffer)
        self.label, self.decode, self.size = label, decode, size
        self.operation = None
        self.handle = win.CreateFile(
            path.value,
            win.GENERIC_READ,
            FILE_SHARE_READ_WRITE,
            0,
            win.OPEN_EXISTING,
            win.FILE_FLAG_OVERLAPPED,
            0,
        )

    def poll(self):
        import _winapi as win

        for _ in range(MAX_REPORTS_PER_TICK):
            if self.operation is None:
                self.operation, _status = win.ReadFile(self.handle, self.size, True)
            count, status = self.operation.GetOverlappedResult(False)
            if status == ERROR_IO_INCOMPLETE:
                break
            op, self.operation = self.operation, None
            if status or count == 0:
                raise OSError(f"HID read failed ({status})")
            yield self.decode(op.getbuffer()[:count])

    def close(self):
        import _winapi as win

        if self.handle is None:
            return
        try:
            if self.operation is not None:
                self.operation.cancel()
                self.operation.GetOverlappedResult(True)
        except OSError as error:
            # A completed read or a disconnected controller can race cancellation.
            if getattr(error, "winerror", None) not in (
                ERROR_NOT_FOUND,
                ERROR_DEVICE_NOT_CONNECTED,
            ):
                raise
        finally:
            handle = self.handle
            self.handle = self.operation = None
            win.CloseHandle(handle)


class HidDeviceInfo(ct.Structure):
    """Stable prefix of HIDAPI's hid_device_info, through the next pointer."""


HidDeviceInfo._fields_ = [
    ("path", ct.c_char_p),
    ("vendor_id", U16),
    ("product_id", U16),
    ("serial_number", PTR),
    ("release_number", U16),
    ("manufacturer_string", PTR),
    ("product_string", PTR),
    ("usage_page", U16),
    ("usage", U16),
    ("interface_number", ct.c_int),
    ("next", ct.POINTER(HidDeviceInfo)),
]


def load_hidapi():
    """Use the OS library so Cascadeur's bundled Python needs no wheel."""
    if sys.platform == "darwin":
        candidates = (
            "/opt/homebrew/opt/hidapi/lib/libhidapi.dylib",
            "/usr/local/opt/hidapi/lib/libhidapi.dylib",
            "libhidapi.dylib",
        )
        hint = "Install or update HIDAPI with Homebrew (brew install hidapi)."
    else:
        candidates = ("libhidapi-hidraw.so.0", "libhidapi-hidraw.so")
        hint = "Install the HIDAPI hidraw library (libhidapi-hidraw0 on Ubuntu)."
    last_error = None
    for library in candidates:
        try:
            return ct.CDLL(library)
        except OSError as error:
            last_error = error
    raise OSError(f"HIDAPI library unavailable. {hint}") from last_error


class HidApi:
    """Discover known SpaceMouse interfaces and open them for input only."""

    def __init__(self):
        self.lib = load_hidapi()
        self.shared_open = sys.platform == "darwin"
        signatures = {
            "hid_init": ([], ct.c_int),
            "hid_enumerate": ([U16, U16], ct.POINTER(HidDeviceInfo)),
            "hid_free_enumeration": ([ct.POINTER(HidDeviceInfo)], None),
            "hid_open_path": ([ct.c_char_p], PTR),
            "hid_read_timeout": ([PTR, PTR, ct.c_size_t, ct.c_int], ct.c_int),
            "hid_close": ([PTR], None),
            "hid_error": ([PTR], ct.c_wchar_p),
        }
        if self.shared_open:
            signatures.update(
                hid_darwin_get_open_exclusive=([], ct.c_int),
                hid_darwin_set_open_exclusive=([ct.c_int], None),
            )
        for name, (args, result) in signatures.items():
            function = getattr(self.lib, name, None)
            if function is None:
                raise OSError(f"HIDAPI lacks {name}. Update the installed HIDAPI library.")
            function.argtypes, function.restype = args, result
        if self.lib.hid_init() != 0:
            raise OSError(self.lib.hid_error(None) or "Cannot initialize HIDAPI")

    def scan(self, _warn=logger.warning):
        # HIDAPI owns the linked list. Copy paths before freeing it, and
        # deduplicate devices that advertise several application usages.
        entries = self.lib.hid_enumerate(0, 0)
        if not entries:
            detail = self.lib.hid_error(None)
            # Older HIDAPI versions return "Success" when no devices exist.
            if detail and detail != "Success" and not detail.startswith("No HID devices"):
                raise OSError(detail)
            return
        devices = {}
        try:
            current = entries
            while current:
                info = current.contents
                current = info.next
                device = info.vendor_id, info.product_id
                if (
                    not info.path
                    or (info.usage_page, info.usage) != (GENERIC_DESKTOP, MULTI_AXIS)
                    or (DEVICE is not None and device != DEVICE)
                ):
                    continue
                label = f"{device[0]:04X}:{device[1]:04X}"
                if device in SPLIT or device in COMBINED:
                    split = device in SPLIT
                    layout = "split" if split else "combined"
                    devices[info.path] = (
                        f"{label} {layout}", partial(space_report, split=split), 64
                    )
                else:
                    devices[info.path] = (f"{label} (unknown report layout)", None, 0)
        finally:
            self.lib.hid_free_enumeration(entries)
        for path, (label, decode, size) in devices.items():
            yield path, label, decode, size

    def open_reader(self, path, label, decode, size):
        if self.shared_open:
            previous = self.lib.hid_darwin_get_open_exclusive()
            self.lib.hid_darwin_set_open_exclusive(0)
            try:
                handle = self.lib.hid_open_path(path)
            finally:
                self.lib.hid_darwin_set_open_exclusive(previous)
        else:
            handle = self.lib.hid_open_path(path)
        if not handle:
            raise OSError(self.lib.hid_error(None) or "HIDAPI could not open the device")
        return HidApiReader(self.lib, handle, label, decode, size)


class HidApiReader:
    def __init__(self, lib, handle, label, decode, size):
        self.lib, self.handle = lib, handle
        self.label, self.decode = label, decode
        self.buffer = ct.create_string_buffer(size)

    def poll(self):
        for _ in range(MAX_REPORTS_PER_TICK):
            count = self.lib.hid_read_timeout(self.handle, self.buffer, len(self.buffer), 0)
            if count == 0:
                return
            if count < 0:
                raise OSError(self.lib.hid_error(self.handle) or "HIDAPI read failed")
            yield self.decode(self.buffer.raw[:count])

    def close(self):
        if self.handle:
            self.lib.hid_close(self.handle)
            self.handle = None


def input_backend():
    if sys.platform == "win32":
        user, hid = windows()
        return partial(scan, user, hid), partial(Reader, user)
    if sys.platform in ("linux", "darwin"):
        backend = HidApi()
        return backend.scan, backend.open_reader
    raise OSError("3D Mouse supports Windows, Linux, and macOS.")


class ControllerInput:
    """Manage HID devices and produce velocities without calling Cascadeur or Qt."""

    def __init__(self, warn=logger.warning):
        self.scan, self.open_reader = input_backend()
        self.motion = Motion()
        self.readers = {}
        self.warn = warn
        self.last_warning = None
        self.last_motion = -math.inf
        self.next_scan = 0.0

    def refresh(self, now):
        self.next_scan = now + SCAN_INTERVAL
        problems = []
        try:
            devices = list(self.scan(problems.append))
        except OSError as error:
            # A transient enumeration failure does not invalidate open handles.
            self.report(f"Cannot scan controllers: {error}")
            return
        found = set()
        for source, label, decoder, size in devices:
            if not decoder or not size:
                continue
            found.add(source)
            if source in self.readers:
                continue
            try:
                self.readers[source] = self.open_reader(source, label, decoder, size)
            except OSError as error:
                problems.append(f"Cannot open {label}: {error}")
        for source in self.readers.keys() - found:
            self.remove(source)
        if problems:
            self.report(" | ".join(problems))

    def report(self, message):
        if message != self.last_warning:
            self.warn(message)
            self.last_warning = message

    def remove(self, source):
        if source == self.motion.source:
            self.motion.clear()
        reader = self.readers.pop(source)
        try:
            reader.close()
        except OSError as error:
            self.report(f"Cannot close {reader.label}: {error}")

    def close(self):
        for source in list(self.readers):
            self.remove(source)
        self.motion.clear()

    def poll(self, now, active):
        # Drain inactive devices too, so old input cannot replay on refocus.
        for source, reader in tuple(self.readers.items()):
            latest = {}
            try:
                for axes in reader.poll():
                    latest.update(axes)
            except OSError as error:
                self.remove(source)
                self.report(f"Cannot read {reader.label}: {error}. Retrying.")
                self.next_scan = now + SCAN_INTERVAL
                continue
            if latest:
                self.last_warning = None
            if active and latest:
                self.motion.update(source, latest, now)

    def sample(self, now, dt, active):
        """Drain queued reports and return a velocity only while moving."""
        self.poll(now, active)
        if not active:
            self.motion.clear()
            return None
        values = self.motion.read(now)
        velocity = self.motion.velocity(values, dt)
        if any(velocity):
            self.last_motion = now
            return velocity
        if now >= self.next_scan and now - self.last_motion >= IDLE_BEFORE_SCAN:
            self.refresh(now)
        return None


# Cascadeur integration. All viewport access stays on the application thread.
def apply_motion(view, motion, dt):
    import csc

    viewport = view.active_viewport()
    if viewport is None:
        return
    utils = csc.view.camera_utils
    for item in utils.get_cameras(view):
        if item.isCustom() and utils.is_camera_active(viewport, item):
            return
    domain = viewport.domain_viewport()
    camera = domain.camera_struct()
    if move_camera(camera, motion, dt):
        domain.set_camera_struct(camera)


def report_warning(message):
    import csc

    view = csc.app.get_application().current_scene()
    if view is None:
        logger.warning("3D Mouse: %s", message)
    else:
        view.domain_scene().warning(f"3D Mouse: {message}")


def main_window():
    """Find the main Qt Quick window, excluding floating editors."""
    try:
        from PySide6 import QtGui, QtQuick
    except ImportError:
        return None
    windows = getattr(QtGui.QGuiApplication, "topLevelWindows", None)
    if windows is None:
        return None
    for window in windows():
        if (
            isinstance(window, QtQuick.QQuickWindow)
            and window.objectName() == "MainWindow"
        ):
            return window
    return None


class Session:
    """Poll while idle and follow the viewport's frame cadence while moving."""

    def __init__(self):
        self.input = ControllerInput(report_warning)
        # Python 3.11's Windows monotonic clock can miss entire 16 ms updates.
        self.clock = time.perf_counter
        self.last = self.clock()
        self.last_log = 0.0
        self.timer = None
        self.app = None
        self.frame_connection = None
        self.frame_dt = None
        self.busy = False

    def start(self):
        from PySide6 import QtCore

        app = QtCore.QCoreApplication.instance()
        if app is None:
            raise RuntimeError("Open a scene in Cascadeur before starting navigation.")
        self.input.refresh(self.clock())
        self.timer = QtCore.QTimer()
        self.timer.setTimerType(QtCore.Qt.PreciseTimer)
        self.timer.timeout.connect(self.on_timer)
        window = main_window()
        if window is not None:
            # Queue on the GUI thread so the camera change requests the next
            # frame instead of being folded into the frame already in progress.
            self.frame_connection = window.afterAnimating.connect(
                self.on_frame, QtCore.Qt.QueuedConnection
            )
        app.aboutToQuit.connect(self.stop)
        self.app = app
        self.timer.start(TIMER_MS)

    def stop(self):
        if self.frame_connection is not None:
            from PySide6 import QtCore

            QtCore.QObject.disconnect(self.frame_connection)
            self.frame_connection = None
        self.frame_dt = None
        if self.app is not None:
            self.app.aboutToQuit.disconnect(self.stop)
            self.app = None
        if self.timer is not None:
            self.timer.stop()
            self.timer.deleteLater()
            self.timer = None
        self.input.close()

    def on_timer(self):
        # Also recover if a hidden window or a stalled renderer stops sending frames.
        if self.frame_dt is not None and self.clock() - self.last < FRAME_TIMEOUT:
            return
        self.tick()

    def on_frame(self):
        if self.frame_dt is not None:
            self.tick()

    def camera_step(self, dt):
        """Average frame timing without changing the clock used for input expiry."""
        step = min(dt, MAX_STEP)
        if not self.frame_connection:
            self.frame_dt = None
            return step
        if self.frame_dt is None:
            self.frame_dt = step
        elif dt < FRAME_TIMEOUT:
            # A queued callback can land just after the recovery timer.
            # Never turn that fraction of a frame into a second full step.
            short = dt < self.frame_dt * 0.5
            self.frame_dt += FRAME_WEIGHT * (step - self.frame_dt)
            if short:
                return step
        return self.frame_dt

    def tick(self):
        if self.busy or self.timer is None:
            return
        self.busy = True
        try:
            self.step()
        except Exception as error:
            import csc

            self.stop()
            view = csc.app.get_application().current_scene()
            if view is not None:
                view.domain_scene().error(f"3D Mouse stopped: {error}")
            else:
                logger.exception("3D Mouse stopped")
        finally:
            self.busy = False

    def step(self):
        import csc
        from PySide6 import QtCore, QtGui

        now = self.clock()
        dt, self.last = now - self.last, now
        gui = QtGui.QGuiApplication
        active = (
            gui.applicationState() == QtCore.Qt.ApplicationActive
            and gui.modalWindow() is None
            and dt <= MAX_FRAME_GAP
        )
        velocity = self.input.sample(now, dt, active)
        if velocity is None:
            self.frame_dt = None
        show_axes = DEBUG and active and now - self.last_log > DEBUG_INTERVAL
        if velocity is None and not show_axes:
            return
        view = csc.app.get_application().current_scene()
        if view is None:
            self.frame_dt = None
            self.input.motion.clear()
            return
        if show_axes:
            values = self.input.motion.read(now)
            if any(values):
                view.domain_scene().info(
                    " ".join(AXIS_NAMES) + ": " + " ".join(f"{v:.2f}" for v in values)
                )
            self.last_log = now
        if velocity is not None:
            apply_motion(view, velocity, self.camera_step(dt))


def start_navigation(scene):
    """Start once, even if a console or menu command already opened the device."""
    import csc

    old = getattr(csc, _KEY, None)
    if old is not None and old.timer is not None:
        return
    session = None
    try:
        validate_settings()
        session = Session()
        session.start()
        setattr(csc, _KEY, session)
    except (OSError, ImportError, RuntimeError, TypeError, ValueError) as error:
        if session:
            session.stop()
        scene.error(f"Cannot start 3D Mouse: {error}")
        return
    if session.input.readers:
        labels = ", ".join(r.label for r in session.input.readers.values())
        scene.success("3D Mouse on: " + labels)
    elif not session.input.last_warning:
        scene.warning("3D Mouse on. Waiting for a compatible controller.")


def run(scene):
    """Toggle manually and cancel any queued automatic start."""
    import csc

    vars(csc).pop(_PENDING, None)
    session = getattr(csc, _KEY, None)
    if session is not None and session.timer is not None:
        session.stop()
        delattr(csc, _KEY)
        scene.info("3D Mouse off")
    else:
        start_navigation(scene)


def _start_when_ready():
    """Command discovery can precede the first scene and its viewport."""
    import csc
    from PySide6 import QtCore

    if getattr(csc, _PENDING, None) is not _start_when_ready:
        return  # A manual toggle or script reload superseded this callback.
    try:
        app = csc.app.get_application()
        view = app.current_scene() if app is not None else None
        if view is None:
            QtCore.QTimer.singleShot(500, _start_when_ready)
            return
        delattr(csc, _PENDING)
        start_navigation(view.domain_scene())
    except Exception:
        vars(csc).pop(_PENDING, None)
        logger.exception("3D Mouse automatic start failed. Try Toggle navigation.")


def __reload_cleanup__():
    """Cascadeur calls this before unloading an installed command."""
    import csc

    if getattr(csc, _PENDING, None) is _start_when_ready:
        delattr(csc, _PENDING)
    session = getattr(csc, _KEY, None)
    if isinstance(session, Session):
        delattr(csc, _KEY)
        session.stop()


# Only Cascadeur's Scripts menu discovery should start navigation. Running this file
# from the console or as a desktop device check must have no startup side effects.
if (
    AUTO_START
    and __name__ == "scripts.mouse3d"
    and sys.platform in SUPPORTED_PLATFORMS
    and "csc" in sys.modules
):
    import csc

    try:
        from PySide6 import QtCore

        setattr(csc, _PENDING, _start_when_ready)
        QtCore.QTimer.singleShot(0, _start_when_ready)
    except (ImportError, RuntimeError, TypeError):
        vars(csc).pop(_PENDING, None)
        logger.exception("Could not schedule 3D Mouse automatic start")


if __name__ == "__main__" and "csc" not in sys.modules:
    try:
        scan_devices, _ = input_backend()
        devices = list(scan_devices())
    except OSError as error:
        raise SystemExit(str(error)) from error
    for _, label, decoder, size in devices:
        print("Ready:" if decoder else "Skipped:", label)
    if not devices:
        print("No multi-axis HID, joystick or gamepad detected.")
