# Third-party components

Time Capture is distributed as source and imports the following libraries at
runtime. They are installed into a local virtual environment by
`setup_windows.bat` and are not vendored into this repository.

| Component | Licence | Notes |
|---|---|---|
| [PySide6](https://pypi.org/project/PySide6/) | LGPL-3.0 | Qt for Python. Imported as a shared library, not modified or linked statically. |
| [openpyxl](https://pypi.org/project/openpyxl/) | MIT | Excel read/write for the project list and weekly exports. |
| Python | PSF-2.0 | The interpreter supplied by the user. |
| PyInstaller (development only) | GPL-2.0 with a linking exception | Used only by `build_exe.bat`; not required to run from source. |

## LGPL note

Distributing the **source** of this application does not create LGPL
obligations beyond keeping the licence notice. Obligations arise only if a
**built binary** (for example the PyInstaller folder) is distributed to third
parties: at that point the PySide6/Qt licence text must accompany it, and
recipients must be able to replace the Qt libraries. Sending someone the
repository URL instead of a binary avoids the question entirely.

Full licence texts are available in `LICENSES/` after running
`setup_windows.bat` (pip installs them into the virtual environment), or from
the links above.
