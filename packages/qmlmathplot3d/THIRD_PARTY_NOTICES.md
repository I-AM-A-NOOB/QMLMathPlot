# Third-party notices

QMLMathPlot3D is distributed under **GPL-3.0-only**; see [`LICENSE`](LICENSE).

The project is informed by GeoGebra's 3D view and math conventions, but **no
GeoGebra-derived code is present in this scaffold yet**. If any source, shader, test
oracle or fixture is ported from GeoGebra in the future, it must be treated as a
derivative work:

- retain the upstream copyright, EUPL-1.2 and non-commercial notices;
- add a prominent "modified YYYY-MM-DD" notice to every derived file;
- ship [`LICENSES/EUPL-1.2.txt`](LICENSES/EUPL-1.2.txt) and this notice in the sdist/wheel;
- run the notice check in the publish workflow (copy `tools/check_notices.py` from
  QMLMathPlot when the first derived file lands).

## Qt / PySide6

PySide6 is licensed under `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`; this project uses
it under GPL-3.0-only. Qt Quick 3D, if adopted as a dependency after the PoC, has its own
Qt licence terms; Qt modules are LGPL/GPL/commercial depending on module and platform.

## NumPy / SymPy (optional)

NumPy is BSD-3-Clause. SymPy is BSD-3-Clause. SymPy is optional and must not be imported by
the UI/core process; the calculator boundary supplies plain `Program3D` data.
