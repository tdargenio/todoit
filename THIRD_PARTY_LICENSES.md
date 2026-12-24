# Third-party licenses

ToDo It's own code is under the [MIT License](LICENSE). It is built on the parts below, which keep their own licenses. License texts for the libraries come with each package when it is installed.

## Windows and Mac app

| Part | License | Used for |
|---|---|---|
| PySide6, Shiboken6 and Qt 6, including Qt WebEngine (Windows) | LGPL-3.0 (used unmodified, as separate library files that can be replaced) | The window and the page inside it |
| Chromium, inside Qt WebEngine (Windows) | BSD-3-Clause and others; see [Qt WebEngine licensing](https://doc.qt.io/qt-6/qtwebengine-licensing.html) | Drawing the page |
| Python | PSF-2.0 | Running the app |
| Python-Apple-support by BeeWare (Mac) | MIT for the packaging; Python is PSF-2.0 | Python inside the Mac app |
| msal | MIT | Optional Microsoft sign-in |
| pymsalruntime (Windows) | MIT | Optional Microsoft sign-in through Windows |
| requests | Apache-2.0 | Optional Microsoft features |
| urllib3, charset-normalizer | MIT | Used by requests |
| idna | BSD-3-Clause | Used by requests |
| certifi | MPL-2.0 (used unmodified) | Trusted website certificates |
| cryptography | Apache-2.0 or BSD-3-Clause | Used by msal |
| PyJWT, cffi | MIT | Used by msal |
| pycparser | BSD-3-Clause | Used by cffi |
| openpyxl, et_xmlfile | MIT | Excel export |
| olefile | BSD-2-Clause | Reading Outlook .msg files |
| pywin32 (Windows) | PSF-2.0 | Windows encryption and Outlook drag and drop |
| winrt packages (Windows) | MIT | Microsoft Store subscription, Windows reminders |

The packaged Windows app can also contain Pillow (HPND), lxml (BSD-3-Clause), bcrypt (Apache-2.0), Brotli (MIT), setuptools (MIT), importlib_metadata (Apache-2.0) and wheel (MIT). The packaging tool picks these up; the app doesn't use them directly.

## Phone app (`mobile/`)

| Part | License |
|---|---|
| React, React Native, Expo and the Expo modules | MIT |
| Async Storage, safe area context, React Native Web | MIT |

The full list, with versions, is in `mobile/package-lock.json`. Nearly all of it is MIT, ISC, BSD or Apache-2.0. Build tools add lightningcss (MPL-2.0) and caniuse-lite data (CC-BY-4.0). node-forge offers BSD-3-Clause or GPL-2.0, and is used here under BSD-3-Clause.

## Fonts and icons

| Part | License |
|---|---|
| Inter, Cormorant Garamond, Caveat, JetBrains Mono | SIL Open Font License 1.1 |
| Tabler Icons | MIT, Copyright (c) Paweł Kuna |

## Tools used to build and test (not part of the app)

PyInstaller (GPL-2.0 with an exception that allows apps built with it to use any license), pytest (MIT), XcodeGen (MIT), TypeScript (Apache-2.0), ESLint (MIT).
