# Cascadeur 3D Mouse

Pan, zoom and orbit the active viewport with a 3D mouse. Install one script on Windows, Linux or macOS. Linux and macOS also require the HIDAPI system library.

Tested with **Cascadeur 2026.2.2 on Windows** and a **3Dconnexion SpaceMouse Pro**. [Check other controllers](#compatibility).

[![Download Cascadeur 3D Mouse (ZIP)](docs/images/download.svg)](https://github.com/Axleonex/cascadeur-3d-mouse/archive/refs/heads/main.zip)

[Linux setup](#linux) · [macOS setup](#macos)

[No administrator access?](#use-the-python-console) · [Troubleshooting](#troubleshooting) · [Update or uninstall](#update-or-uninstall)

## Quick start

### Windows

**Already have [mouse3d.py](scripts/mouse3d.py)?** Open its folder in File Explorer and start at step 3. To download just that file, follow the link and click **Download raw file**.

1. Click **Download ZIP** above. In File Explorer, right-click the downloaded ZIP and choose **Extract All**.
2. Open the extracted folder. Inside **cascadeur-3d-mouse-main**, open **scripts**. Leave the window showing **mouse3d.py** open.
3. Copy the folder path below. Back in File Explorer, press **Ctrl+N** to open a second window. Press **Ctrl+L** to select the address bar, **Ctrl+V** to paste the path, then **Enter**.

   ```text
   C:\Program Files\Cascadeur\resources\scripts\python\scripts\
   ```

   **Note** — If you installed Cascadeur elsewhere, open its installation folder and follow `resources\scripts\python\scripts`. The last `scripts` folder is inside `python`.

4. In the first window, select **only** `mouse3d.py` and press **Ctrl+C**. Switch to the second window and press **Ctrl+V**. If Windows asks for administrator permission and you don't have it, [use the Python Console](#use-the-python-console) instead.

   **Check the location.** The file path should end in `python\scripts\mouse3d.py`. If you see **commands** and **scripts** side by side, open **scripts** and put the file inside it.

5. Open Cascadeur. If it's already open, choose **Commands → Reload scripts** or save your work and restart Cascadeur. Look under **Scripts** for the 3D mouse toggle.


### Linux

Linux support is experimental and uses known 3Dconnexion SpaceMouse report layouts. Start with a USB connection.

1. Install the HIDAPI hidraw library. On Ubuntu or Debian, run the following in a terminal. On other distributions, install the package that provides `libhidapi-hidraw.so.0`.

   ```bash
   sudo apt install libhidapi-hidraw0
   ```

2. Download and extract the ZIP. Copy `scripts/mouse3d.py` into Cascadeur's `resources/scripts/python/scripts/` folder inside the extracted Cascadeur installation.
3. Restart Cascadeur, connect the controller and open a scene. If Cascadeur cannot see or open the controller, follow [Linux device permissions](#linux-device-permissions).

### macOS

macOS support is experimental and targets Cascadeur on Apple silicon with a known 3Dconnexion SpaceMouse.

1. Run `brew install hidapi` in Terminal using the Apple silicon Homebrew installation under `/opt/homebrew`. See the [Homebrew HIDAPI package](https://formulae.brew.sh/formula/hidapi).
2. Download and extract the ZIP. In Finder, right-click **Cascadeur.app**, choose **Show Package Contents**, and look for `Contents/Resources/scripts/python/scripts/`. Copy `mouse3d.py` from the downloaded ZIP's `scripts` folder into that existing folder. If your installation uses a different location, see [Find the active scripts folder](#find-the-active-scripts-folder).
3. Restart Cascadeur and open a scene. Try a wired connection first. If another app or the vendor driver holds exclusive access, quit it temporarily and retry.

### Find the active scripts folder

If Cascadeur uses a custom `ScriptsDir`, its menu scripts go in the `python/scripts` subfolder. To find the active path, open **Window → Python Console**, paste these lines into the editor and click **Execute**. Look in **Window → Event Log** for the folder.

```python
import scripts
print(*scripts.__path__, sep="\n")
```

### Start and stop navigation

**Navigation starts automatically** when you open your first scene after launching Cascadeur. Reloading scripts also starts it if a scene is open. You can connect your controller before or after opening the scene.

Click inside the viewport and gently push or twist the controller. The view should move, then stop when you let go.

To turn navigation off or back on, open **Scripts**, hover over **3D Mouse** (outlined in red below), then click **Toggle navigation** in the submenu.

![Cascadeur's Scripts menu with 3D Mouse highlighted at the top and an arrow pointing to its submenu](docs/images/3d-mouse-menu.png)

Navigation stays off across scene changes until you turn it on, reload scripts or restart Cascadeur. To start in manual mode every time, set `AUTO_START = False` near the top of the installed file and restart Cascadeur.

To check the result, open **Window → Event Log**. Look for `3D Mouse on` with your device ID, a waiting message or `3D Mouse off`.

![Window menu with Event Log highlighted below Python Console](docs/images/event-log.png)

## Troubleshooting

| Problem | What to try |
| --- | --- |
| **3D Mouse** is missing from **Scripts** | Check that `mouse3d.py` is directly inside Cascadeur's `scripts` folder. If you copied an extra `scripts` folder, move just the file up one level. Choose **Commands → Reload scripts**. |
| The filename looks wrong or you see `FileNotFoundError` | In File Explorer, enable **File name extensions** under **View** (on Windows 11, **View → Show**). Check for `mouse3d.py`. Rename a duplicate such as `mouse3d (1).py` if needed. If it ends in `.txt` or `.html`, use **Download raw file** again. |
| Windows won't let you copy the file | Use the [console method](#use-the-python-console) below. It runs the file from Downloads. |
| The log says **Waiting for a compatible controller** | Reconnect the device, release the cap and wait a few seconds. Try USB if available. Check [controller compatibility](#compatibility). |
| The log says **3D Mouse on**, but the view stays still | Close any dialogs, select a standard viewport instead of a custom scene camera and keep Cascadeur in focus. |
| The viewport pauses during movement | Disconnect any automated tools inspecting Cascadeur's interface and try again. In a Cube scene test, ending an inspection session restored smooth redraws. |
| The log says **Cannot start 3D Mouse** | Read the rest of the message. If you changed settings, try a fresh copy of the script. Include the error in your [device report](#report-a-device-issue). |

### Linux device permissions

If your desktop does not grant access to the wired controller, add a device-specific udev rule with your controller's USB vendor and product IDs. For example, the wired SpaceMouse Pro seen on Windows used `046d:c62b`. Put the following line in `/etc/udev/rules.d/70-cascadeur-spacemouse.rules` and substitute the lowercase IDs for your own device. Keep the rule scoped to the controller. [HIDAPI udev examples](https://github.com/libusb/hidapi/blob/master/udev/69-hid.rules)

```text
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c62b", TAG+="uaccess"
```

Run `sudo udevadm control --reload-rules`, unplug and reconnect the controller, then run Cascadeur as your normal desktop user.

## Use the Python Console

Use this alternative to try the script without administrator access. It starts manually each session. Skip this section if you installed the menu command above.

1. Put [mouse3d.py](scripts/mouse3d.py) directly in your **Downloads** folder. If you downloaded the ZIP, copy the file out of the extracted `scripts` folder first.
2. Connect your controller, open a scene and choose **Window → Python Console**.

   ![Window menu with Python Console highlighted](docs/images/python-console.png)

3. Save any code you want to keep from the upper editor. Replace the editor contents with this entire block.

   ```python
   import runpy
   from pathlib import Path
   import csc

   script = Path.home() / "Downloads" / "mouse3d.py"
   scene = csc.app.get_application().current_scene().domain_scene()
   runpy.run_path(str(script))["run"](scene)
   ```

4. Click **Execute**, close the console and test the viewport. Run the same block again to stop navigation.

If your Downloads folder is in a different location, replace the `script =` line with the actual path, for example `script = Path(r"D:\Downloads\mouse3d.py")`.

## Update or uninstall

For a menu installation, save your work and close Cascadeur. Replace `mouse3d.py` in the `scripts` folder to update, or remove only that file to uninstall. Reopen Cascadeur. If a Cascadeur update removes the command, repeat the [installation](#quick-start).

For the console method, stop navigation and replace or remove the file in Downloads.

## Compatibility

| Input | Coverage |
| --- | --- |
| 3Dconnexion SpaceMouse Pro, USB 046D:C62B | Tested with physical hardware on Windows. Linux and macOS support the same report profile and still need hardware testing. |
| SpaceNavigator, SpaceExplorer, SpacePilot, SpaceMouse Compact, Wireless, Pro Wireless and Enterprise families | Includes profiles for common split and combined HID reports. Individual models and receiver revisions still need physical testing. |
| Other brands and DIY controllers | On Windows, reads Generic Desktop multi-axis controllers with at least three standard HID axes. Linux and macOS currently need a known SpaceMouse report profile. |
| Controllers exposed as a joystick or gamepad | On Windows, opt in to one vendor/product ID with `DEVICE`. Only standard centered axes are supported. |
| Keyboard or 2D mouse emulation, proprietary SDK-only devices and serial controllers | Additional input adapters are required. |

The viewport integration was tested in Cascadeur 2026.2.2 on Windows. Its spherical viewport exposes position, target and projection. Independent camera roll is unavailable through that structure. The script can read six axes and maps five to navigation. Device buttons are ignored. The default setup expects a spring-centered controller sending repeated motion reports. Stale values expire after 150 ms.

## Advanced settings

<details>
<summary>List device IDs, change sensitivity or reverse an axis</summary>

To list device IDs, open **[PowerShell]** in the extracted folder that contains `scripts`. This optional check uses desktop Python. If you downloaded only the script, open PowerShell in its folder and use `python -B .\mouse3d.py`.

```powershell
python -B .\scripts\mouse3d.py
```

On Linux and macOS, use `python3 -B scripts/mouse3d.py` from the extracted folder. This check uses HIDAPI.

This lists eligible devices without starting navigation. A detected ID confirms enumeration. Access can still fail if another application holds the device exclusively. If necessary, try a wired connection or a standard multi-axis HID mode. The script scans every two seconds while idle and defers scans during movement. If you change controllers, release the cap for a moment.

Change the constants near the top of the script while navigation is off. Run the console snippet again or reload the installed command to pick up changes.

- `DEVICE = None` allows any supported multi-axis device. Set `DEVICE = (0x046D, 0xC62B)` to select the tested Pro. Substitute the two hexadecimal values printed for a different device.
- `AXES = (1, -3, -2, -4, 6)` lists pan right, pan up, zoom in, pitch and yaw. Inputs 1 through 6 are X, Y, Z, Rx, Ry and Rz. Reverse a sign to invert a control, use 0 to disable one, or substitute 5 for 6 if the twist axis differs.
- `DEBUG = True` shows normalized input values in the Event log. Turn it off after calibration.
- Raise `DEAD_ZONE` from 0.06 to 0.10 to reduce drift. Keep it below 1. Reduce `PAN_SPEED`, `ZOOM_SPEED` or `ORBIT_SPEED` for finer control.
- `SMOOTH_SECONDS = 0.028` filters small changes in speed during a sustained push. Try `0.014` for a faster response or `0` for direct input. Centering or reversing an axis takes effect immediately.
- `FRAME_WEIGHT = 0.18` smooths changes in frame duration during movement. Set it to `1` to use each measured duration directly. The camera step is limited to 32 ms. Controller expiry and focus checks always use real elapsed time.

</details>

## Report a device issue

[Open an issue](https://github.com/Axleonex/cascadeur-3d-mouse/issues/new) with your controller model, USB or wireless connection, operating system and Cascadeur versions, and any device ID or error shown in the Event Log. Describe which movements work and which axes are missing or reversed.

## Development

See [Contributing](CONTRIBUTING.md) for the code layout, tests, pull requests and technical references.

## License

Copyright © 2026 Axleonex. Released under the [MIT License](LICENSE). The standalone script includes the same license notice.
