# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['todoit.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'PyQt5', 'django', 'pygame', 'torch', 'torchvision', 'torchaudio', 'tensorflow', 'keras', 'sklearn', 'scipy', 'numba', 'llvmlite', 'matplotlib', 'cv2', 'transformers', 'sentence_transformers', 'spacy', 'thinc', 'librosa', 'h5py', 'google', 'googleapiclient', 'grpc', 'jinja2', 'docutils', 'pytest', 'pygments', 'plotly', 'gevent', 'sympy', 'anyio', 'cryptography.hazmat.backends.openssl', 'test', 'unittest', 'curses', 'email.mime.audio', 'email.mime.image', 'email.mime.application'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='dottpro',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['dottdesktop.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='dottpro',
)
