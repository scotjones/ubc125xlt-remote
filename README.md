# UBC125XLT Remote

A Windows desktop app to watch and operate a Uniden UBC125XLT scanner over USB.

Free forever. If it's useful, you can [buy me a coffee](https://www.paypal.me/ScotJones).

This is an independent project, not made or endorsed by Uniden. Uniden and
UBC125XLT are names of Uniden's products and are used here only to say which
scanner the app works with.

## Run it

Double-click **run.bat**. It uses the Python virtual environment in `.venv`
(Python 3.12 + pyserial, all inside this folder; nothing installed system-wide).
If `.venv` is ever deleted, run.bat rebuilds it on first launch.

The app finds the scanner by itself: it looks for the port with Uniden's USB
ID (1965:0018), so it works whatever COM number Windows gives it on a PC. It
remembers the port that worked last time. The Port list shows every COM port
with a description; pick one to connect to it. **Search** rescans, and if no
port has Uniden's ID it asks each non-Bluetooth port for its model name. Close the Uniden/other scanner software
first: only one program can hold the port.

## Installer (.msi)

`dist\UBC125XLT-Remote-<version>-setup.msi` installs the app with Python,
tkinter and pyserial bundled in, so the PC needs nothing else. The wizard:

1. Welcome
2. Install folder: default `C:\Program Files\UBC125XLT Remote` (all users
   of the PC), with **Change...** to pick another
3. Shortcuts: tick-boxes for a Desktop shortcut and a Start menu folder
   (the folder also has an "Uninstall" shortcut)
4. Install (Windows asks for admin permission, as it's for all users)

Uninstall from Settings > Apps (or the Start menu "Uninstall" shortcut): it
removes the program files and shortcuts. Your remembered COM port stays in
`%APPDATA%\UBC125XLT Remote` (a tiny settings file).

The installer isn't code-signed, so Windows SmartScreen may say "Windows
protected your PC": click **More info**, then **Run anyway**.

To rebuild it after changing the code, bump `VERSION` in setup_msi.py, then:

    .\build_installer.ps1

That first draws the app icon (`icons.py`, design A; needs Pillow in
`.venv-build`), runs cx_Freeze (in `.venv-build`) to bundle the app, then WiX 5 (a local
copy in `tools\`, installed with `dotnet tool install wix --version 5.0.2
--tool-path .\tools` plus `tools\wix.exe extension add -g
WixToolset.UI.wixext/5.0.2`) to make the .msi from `installer\UBC125XLT.wxs`.

To see all the icon designs: `.venv-build\Scripts\python.exe icons.py preview icons.png`.

## What's on screen

- **Left: the scanner itself**, drawn after the photo of the UBC125XLT. The
  orange screen mirrors the real one live (from `STS`). Click the keys as you
  would on the scanner. The knob on top: click its left side to turn left,
  right side to turn right, middle to push. The mouse wheel over the scanner
  also turns it. The power key is deliberately disabled.
- **Right panel**: frequency, channel name and number, modulation, squelch
  open/closed, mute, and a signal meter (from `GLG` and `PWR`).
- **Close Call button**: shows the current Close Call mode and lets you pick
  Off, DND, Priority or Close Call Only. The app does this by stepping through
  the scanner's own Close Call menu (Func + Hold), which takes about 3 seconds.
  Leaving Close Call Only (press Scan) switches Close Call to Off, as the
  scanner itself does. Only works while scanning, not on Hold.
- **Banks row**: boxes 1-9, 0 (bank 10) and C (Close Call Hits: the last 10
  Close Call finds, cleared when the scanner is switched off). Green = bank is in the scan, grey = left out,
  amber outline = the bank being scanned now. Click a box to switch that bank
  on or off. This only works while scanning (it presses the bank's number key,
  just like on the scanner); while held the boxes show the last known state.
  If you switch off every bank the scanner refuses the last one.
- **Buttons**: Scan, Hold, ◀ ▶ (same as turning the scroll control), Func,
  Srch, Push, E/Yes, ./No/Pri, L/O (asks before locking out), digits 0-9.
- **Volume / Squelch**: − and + set levels 0-15 directly.
- **Command log**: tick to see every command sent and the reply.

Keyboard: Space = Hold, S = Scan, ←/→ = scroll, ↑/↓ = volume.

## Status of each control

Confirmed on the scanner: Scan, Hold, ◀, ▶, volume/squelch reading.
Buttons marked `*` follow the BC125AT key codes and are not yet confirmed;
if the scanner rejects one it replies `ERR` and nothing happens.

## Safety

The app never enters program mode and never writes channel memory. It does
not send the power key, power-off (`POF`) or the `WIN` stream command, which
can lock the scanner up until it is power-cycled.

## Files

- `scanner_app.py` – the window (tkinter)
- `scanner_link.py` – serial protocol and polling thread
- `run.bat`, `requirements.txt`
