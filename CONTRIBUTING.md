# Contributing to Cascadeur 3D Mouse

For installation, see the [quick start](README.md#quick-start). The tools below are for development only.

## Code layout

The script stays in one file. Windows uses Raw Input and HID. Linux and macOS use the [HIDAPI library](https://libusb.info/hidapi/group__API.html). `ControllerInput` manages connections and passes the latest axis values to `Motion` for mapping and smoothing. `Session` polls for initial input every 16 ms. While moving, it queues a camera update from the main window's [Qt Quick frame signal](https://doc.qt.io/qt-6/qquickwindow.html#afterAnimating). The timer takes over if the signal is unavailable or frames stall for 45 ms. `apply_motion` checks the active viewport before calling `move_camera`.

## Verification

The [unit tests](tests/test_mouse3d.py) simulate controller reports and viewport access. They run without Cascadeur or a connected controller. The [workflow](.github/workflows/tests.yml) tests Python 3.11 and 3.14 on Windows, Linux and macOS. It also checks that the native HIDAPI library loads on Linux and macOS. To run the unit tests locally, use a desktop Python environment from the repository root. In the commands below, replace `python` with `python3` if needed.

```powershell
python -m pip install --only-binary=:all: numpy
python -B -m unittest discover -s tests -v
```

For a hardware check, use a disposable scene. Try each motion separately, release the cap and check for drift. Toggle navigation off and confirm the controller no longer changes the view.

## Pull requests

See [Report a device issue](README.md#report-a-device-issue) for what to include in a compatibility report.

For code changes, run the tests above and include a regression test when possible. Keep the command self-contained so users can install it by downloading a single file.

## References

- [Cascadeur Python scripting](https://cascadeur.com/help/tools/animation_tools/python_scripting_in_cascadeur)
- [Cascadeur camera API](https://cascadeur.com/python-api/csc.html)
- [Microsoft HID value capabilities](https://learn.microsoft.com/en-us/windows-hardware/drivers/hid/value-capability-arrays)
- [PySpaceMouse 2.0.0](https://pypi.org/project/pyspacemouse/2.0.0/) provided a reference for device mappings.
