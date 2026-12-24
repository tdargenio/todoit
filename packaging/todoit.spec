from PyInstaller.utils.hooks import collect_submodules
# PyInstaller spec for ToDo It v24 (one-folder build, windowed).
# Run from the project root:  pyinstaller packaging\todoit.spec --noconfirm
from pathlib import Path

ROOT = Path(SPECPATH).parent

a = Analysis(
    [str(ROOT / 'packaging' / 'launch.py')],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / 'todoit' / 'ui'), 'todoit/ui'), (str(ROOT / 'LICENSE'), '.'), (str(ROOT / 'THIRD_PARTY_LICENSES.md'), '.')],
    hiddenimports=[
        'todoit.app', 'todoit.bridge',
        # core modules imported lazily (export, licensing purchase, account/notify seams) + Excel export
        *collect_submodules('todoit'), *collect_submodules('msal'), 'pymsalruntime', 'requests', 'win32crypt', 'openpyxl', 'openpyxl.cell._writer', 'et_xmlfile',
        'winrt.windows.services.store', 'winrt.windows.foundation', 'winrt.windows.foundation.collections',
        'winrt.windows.ui.notifications', 'winrt.windows.data.xml.dom',
        # attachments: Outlook .msg reading and saving dragged Outlook messages
        'olefile', 'win32com', 'win32com.client', 'pythoncom', 'pywintypes',
    ],
    excludes=[
        'tkinter', 'PyQt5', 'PyQt6', 'pandas', 'numpy', 'matplotlib', 'scipy', 'torch', 'tensorflow', 'cv2',
        'PySide6.QtQuick3D', 'PySide6.Qt3DCore', 'PySide6.QtMultimedia', 'PySide6.QtCharts', 'PySide6.QtDataVisualization',
        'PySide6.QtBluetooth', 'PySide6.QtSensors', 'PySide6.QtSerialPort', 'PySide6.QtDesigner', 'PySide6.QtPdf',
        'pytest', 'unittest', 'pydoc', 'test',
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True,
    name='ToDoIt', console=False, upx=False,
    icon=str(ROOT / 'todoit' / 'ui' / 'assets' / 'app.ico'),
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name='ToDoIt')
