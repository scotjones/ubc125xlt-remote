"""Build a Windows installer (.msi) for UBC125XLT Remote with cx_Freeze.

Uses the separate build environment in .venv-build (so the normal .venv that
run.bat uses stays untouched):

    .venv-build\\Scripts\\python.exe setup_msi.py bdist_msi

The installer lands in dist\\. It bundles Python, tkinter and pyserial, so the
target PC needs nothing else installed.
"""

from cx_Freeze import Executable, setup

APP_NAME = "UBC125XLT Remote"
EXE_NAME = f"{APP_NAME}.exe"
VERSION = "1.1.0"
# Keep this GUID fixed forever: it lets a newer .msi replace an older install.
UPGRADE_CODE = "{6B0E3C52-6F1E-4C8A-9E0B-2A7C1D5F9B41}"

shortcuts = [
    # (Shortcut, Directory_, Name, Component_, Target, Arguments, Description,
    #  Hotkey, Icon, IconIndex, ShowCmd, WkDir)
    ("DesktopShortcut", "DesktopFolder", APP_NAME, "TARGETDIR",
     f"[TARGETDIR]{EXE_NAME}", None, "Remote control for the UBC125XLT scanner",
     None, None, None, None, "TARGETDIR"),
    ("StartMenuShortcut", "ProgramMenuFolder", APP_NAME, "TARGETDIR",
     f"[TARGETDIR]{EXE_NAME}", None, "Remote control for the UBC125XLT scanner",
     None, None, None, None, "TARGETDIR"),
]

setup(
    name=APP_NAME,
    version=VERSION,
    description="Remote control for the Uniden UBC125XLT scanner",
    executables=[Executable("scanner_app.py", base="gui", target_name=EXE_NAME)],
    options={
        "build_exe": {
            "packages": ["serial", "tkinter"],
            "excludes": ["unittest", "pydoc_data", "test"],
            "include_msvcr": True,
        },
        "bdist_msi": {
            "upgrade_code": UPGRADE_CODE,
            "add_to_path": False,
            "all_users": False,  # per-user install: no admin prompt needed
            "initial_target_dir": rf"[LocalAppDataFolder]Programs\{APP_NAME}",
            "data": {"Shortcut": shortcuts},
            "summary_data": {"author": "Scot"},
        },
    },
)
