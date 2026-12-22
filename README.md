# Cascadeur 3D Mouse for Windows

Pan, zoom and orbit the standard active viewport. The script reads a 3D controller through Windows HID and uses Cascadeur's own camera API. It leaves custom scene cameras, animation keys, the system pointer and device settings alone.

## Quick start

Tested with **Cascadeur 2026.2.2 on Windows** and a 3Dconnexion SpaceMouse Pro. The command uses Cascadeur's bundled Python, NumPy and PySide6. You can try it without administrator access or additional packages.

1. Open [mouse3d.py](commands/mouse3d.py) on GitHub and choose **Download raw file**. Save it as `mouse3d.py` in your Downloads folder.
2. Connect your controller, open a scene in Cascadeur and choose **Window → Python Console**.
3. Replace the upper editor's default text with the following code. If you saved the file elsewhere, change `script` to the full path to that file.

```python
import runpy
from pathlib import Path
import csc

script = Path.home() / "Downloads" / "mouse3d.py"
scene = csc.app.get_application().current_scene().domain_scene()
runpy.run_path(str(script))["run"](scene)
```

4. Click **Execute**. The Event log shows the device ID or a waiting message. Close the console and try a gentle push or twist. Keep Cascadeur in focus.
5. Execute the same snippet again to switch navigation off. A new Cascadeur session starts with navigation off.

### Optional menu installation

For the default Windows installation, copy only [mouse3d.py](commands/mouse3d.py) into `C:\Program Files\Cascadeur\resources\scripts\python\commands\`. This directory may require administrator access. For a custom ScriptsDir use its `python\commands` directory. Select **Commands → Reload scripts** or restart Cascadeur. Use **Commands → 3D Mouse → Toggle navigation**. Switch it off before reloading scripts. To uninstall, stop navigation, remove only that copy and reload scripts. An application update may replace installed commands.

## Compatibility

| Input | Coverage |
| --- | --- |
| 3Dconnexion SpaceMouse Pro, USB 046D:C62B | Tested with physical hardware. Windows reports XYZ and rotation separately. |
| SpaceNavigator, SpaceExplorer, SpacePilot, SpaceMouse Compact, Wireless, Pro Wireless and Enterprise families | Includes profiles for common split and combined HID reports. Individual models and receiver revisions still need physical testing. |
| Other brands and DIY controllers | Automatically reads Generic Desktop multi-axis controllers with at least three standard HID axes. A vendor-specific layout may need an adapter. |
| Controllers exposed as a joystick or gamepad | Opt in to one vendor/product ID with `DEVICE`. Only standard centered axes are supported. |
| Keyboard or 2D mouse emulation, proprietary SDK-only devices and serial controllers | Additional input adapters are required. |

Cascadeur 2026.2.2 on Windows is the target. Its spherical viewport exposes position, target and projection. Independent camera roll is unavailable through that structure. The script can read six axes and maps five to navigation. Device buttons are ignored. The default setup expects a spring-centered controller sending repeated motion reports. Stale values expire after 150 ms.

## Check devices and tune movement

From the repository root in **[PowerShell]**, run the following with desktop Python. If you downloaded only the script, open PowerShell in its folder and use `python -B .\mouse3d.py`.

```powershell
python -B .\commands\mouse3d.py
```

This lists eligible devices without starting navigation. A detected ID confirms enumeration. Access can still fail if another application holds the device exclusively. If necessary, try a wired connection or a standard multi-axis HID mode. The script scans every two seconds while idle and defers scans during movement. If you change controllers, release the cap for a moment.

Change the constants near the top of the script while navigation is off. Run the console snippet again or reload the installed command to pick up changes.

- `DEVICE = None` allows any supported multi-axis device. Set `DEVICE = (0x046D, 0xC62B)` to select the tested Pro. Substitute the two hexadecimal values printed for a different device.
- `AXES = (1, -3, -2, -4, 6)` lists pan right, pan up, zoom in, pitch and yaw. Inputs 1 through 6 are X, Y, Z, Rx, Ry and Rz. Reverse a sign to invert a control, use 0 to disable one, or substitute 5 for 6 if the twist axis differs.
- `DEBUG = True` shows normalized input values in the Event log. Turn it off after calibration.
- Raise `DEAD_ZONE` from 0.06 to 0.10 to reduce drift. Keep it below 1. Reduce `PAN_SPEED`, `ZOOM_SPEED` or `ORBIT_SPEED` for finer control.
- `SMOOTH_SECONDS = 0.028` filters small changes in speed during a sustained push. Try `0.014` for a faster response or `0` for direct input. Centering or reversing an axis takes effect immediately.
- `FRAME_WEIGHT = 0.18` smooths changes in frame duration during movement. Set it to `1` to use each measured duration directly. The camera step is limited to 32 ms. Controller expiry and focus checks always use real elapsed time.

## Troubleshooting

If the viewport pauses every few frames, try the same movement after disconnecting automated tools that inspect Cascadeur’s interface. In a Cube scene test, an inspection session kept Cascadeur busy even after the Python Console closed. Ending the inspection session restored smooth redraws with the 3D mouse command still enabled.

If navigation fails to start, check Cascadeur’s **Event log**. Invalid axis mappings, dead zones and smoothing values are reported before the script opens a controller. If a device fails during navigation, the script releases its motion, reports the failing operation and retries detection while idle. Other working controllers remain available.

## Code layout

The command stays in one file. `Reader` reads one HID controller. `ControllerInput` manages connections and passes the latest axis values to `Motion` for mapping and smoothing. `Session` polls for initial input every 16 ms. While moving, it queues a camera update from the main window's [Qt Quick frame signal](https://doc.qt.io/qt-6/qquickwindow.html#afterAnimating). The timer takes over if the signal is unavailable or frames stall for 45 ms. `apply_motion` checks the active viewport before calling `move_camera`.

## Verification

The [unit tests](tests/test_mouse3d.py) simulate controller reports and viewport access. They run without Cascadeur or a connected controller. The [Windows workflow](.github/workflows/tests.yml) tests Python 3.11 and 3.14. To run them locally, use a desktop Python environment in **[PowerShell]** from the repository root.

```powershell
python -m pip install --only-binary=:all: numpy
python -B -m unittest discover -s tests -v
```

For a hardware check, use a disposable scene. Try each motion separately, release the cap and check for drift. Toggle navigation off and confirm the controller no longer changes the view.

## Contributing

Device reports and pull requests are welcome. For a compatibility report, include your controller model, USB or wireless connection, the device ID from the detection command, and your Windows and Cascadeur versions. Describe which movements work and which axes are missing or reversed.

For code changes, run the tests above and include a regression test when possible. Keep the command self-contained so users can install it by downloading a single file.

## References

- [Cascadeur Python scripting](https://cascadeur.com/help/tools/animation_tools/python_scripting_in_cascadeur)
- [Cascadeur camera API](https://cascadeur.com/python-api/csc.html)
- [Microsoft HID value capabilities](https://learn.microsoft.com/en-us/windows-hardware/drivers/hid/value-capability-arrays)
- [PySpaceMouse 2.0.0](https://pypi.org/project/pyspacemouse/2.0.0/) provided a reference for device mappings.

## License

Copyright © 2026 Axleonex. Released under the [MIT License](LICENSE). The standalone script includes the same license notice.
