# Third-party notices

This file is included in source and binary distributions. The licence text for QMLMathPlot
itself is in [`LICENSE`](LICENSE). GeoGebra-derived material is additionally covered by the
European Union Public Licence v. 1.2, reproduced in
[`LICENSES/EUPL-1.2.txt`](LICENSES/EUPL-1.2.txt).

## GeoGebra

Parts of QMLMathPlot and QMLMathPlot3D are a Python/GLSL translation and port of GeoGebra's
mathematical plotting code. The derived files are:

- `packages/qmlmathplot/src/qmlmathplot/ggb_path.py`
- `packages/qmlmathplot/src/qmlmathplot/curveplotter.py`
- `packages/qmlmathplot/src/qmlmathplot/calc/interval.py`
- `packages/qmlmathplot/src/qmlmathplot/calc/interval_reference.py`
- `packages/qmlmathplot/src/qmlmathplot/calc/ggb_eligibility.py`
- `packages/qmlmathplot/src/qmlmathplot/calc/ggb_compute.py`
- `packages/qmlmathplot/src/qmlmathplot/calc/ggb_reference.py`
- `packages/qmlmathplot/src/qmlmathplot/shaders/interval_lib.glsl`
- `packages/qmlmathplot/src/qmlmathplot/shaders/path_state.glsl`
- `packages/qmlmathplot/src/qmlmathplot/shaders/interval_path.comp`
- `packages/qmlmathplot3d/src/qmlmathplot3d/implicit.py`
- `packages/qmlmathplot3d/src/qmlmathplot3d/curves.py`
- `packages/qmlmathplot3d/src/qmlmathplot3d/quadrics.py`

Relevant upstream areas include:

- `source/shared/common/src/main/java/org/geogebra/common/euclidian/plot/interval/`
- `source/shared/common/src/main/java/org/geogebra/common/kernel/interval/`
- `source/shared/common/src/main/java/org/geogebra/common/kernel/interval/function/`
- `source/shared/common/src/main/java/org/geogebra/common/euclidian/plot/` (`CurvePlotter`,
  `CurveSegmentPlotter`)
- `source/shared/common/src/main/java/org/geogebra/common/geogebra3D/kernel3D/implicit3D/`
  (`GeoImplicitSurface` marching-cubes table and cube numbering)
- `source/shared/common/src/main/java/org/geogebra/common/geogebra3D/euclidian3D/openGL/`
  (`PlotterBrush`, `PlotterSurface` longitude formulas)
- `source/shared/common/src/main/java/org/geogebra/common/geogebra3D/euclidian3D/draw/`
  (`DrawConic3D`, `DrawQuadric3D` visibility/clipping and quadric paths)

Upstream project: <https://github.com/geogebra/geogebra>.

### Upstream notice

The upstream files carry the following notice (retained verbatim below):

> GeoGebra - Dynamic Mathematics for Everyone
> Copyright (c) GeoGebra GmbH, Altenbergerstr. 69, 4040 Linz, Austria
> https://www.geogebra.org
>
> This file is licensed by GeoGebra GmbH under the EUPL 1.2 licence and
> may be used under the EUPL 1.2 in compatible projects (see Article 5
> and the Appendix of EUPL 1.2 for details).
> You may obtain a copy of the licence at:
> https://interoperable-europe.ec.europa.eu/collection/eupl/eupl-text-eupl-12
>
> Note: The overall GeoGebra software package is free to use for
> non-commercial purposes only.
> See https://www.geogebra.org/license for full licensing details

### Modifications and licence compatibility

The files listed above were translated, ported and modified by QMLMathPlot contributors in
2026. Each derived source file carries a prominent notice stating that it was modified and
the date of modification, as required by EUPL-1.2 Article 5 (Attribution right).

Latest modification: 2026-12-28.

This project is distributed under **GPL-3.0-only**. GNU GPL v3 is a Compatible Licence in
the EUPL-1.2 Appendix; under EUPL-1.2 Article 5 (Compatibility clause), a derivative based
on EUPL-1.2 material and another work under a Compatible Licence may be distributed under
the terms of that Compatible Licence. The upstream GeoGebra copyright, licence notice and
non-commercial note are retained; a copy of the EUPL-1.2 text is distributed in
`LICENSES/EUPL-1.2.txt`; and the corresponding source is available from this project's
repository.

The non-commercial note above is part of GeoGebra's upstream notices for the overall
GeoGebra package. QMLMathPlot preserves it verbatim; this notice is not legal advice and
does not determine whether a particular use is permitted. Distributors and commercial users
must review the upstream terms at <https://www.geogebra.org/license> and take their own
advice where necessary.

### Test fixtures and oracle harness

`tests/fixtures/ggb_oracle/` and `tests/fixtures/ggb_curve_plotter/` contain test data
generated from the real GeoGebra implementation by `tools/ggb_oracle/GgbOracleTest.java`
(baseline commit `ae21d678407`). They are test-only outputs, not part of the runtime
package, and are distributed with the same attribution and licence notices. The Java harness
is test-only tooling that uses GeoGebra's test APIs; it is not part of the installed package.

## Qt / PySide6

PySide6 is licensed under `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`; QMLMathPlot uses
it under GPL-3.0-only. Qt itself is distributed under LGPL-3.0 / GPL-3.0 / commercial terms
depending on the module and platform. See the licence files shipped with the PySide6 wheel.

## NumPy

NumPy is distributed under the BSD-3-Clause licence. See
<https://github.com/numpy/numpy/blob/main/LICENSE.txt>.

## SymPy / mpmath

SymPy is distributed under the BSD-3-Clause licence; mpmath is distributed under the
BSD-3-Clause licence. See <https://github.com/sympy/sympy/blob/master/LICENSE> and
<https://github.com/mpmath/mpmath/blob/master/LICENSE>.

## Matplotlib (optional)

The optional matplotlib hand-off depends on matplotlib, which is distributed under the
matplotlib licence (PSF-based). See
<https://matplotlib.org/stable/users/project/license.html>. The bundled Matplotlib style
sheets are shipped with `qmlmathplot-core` under that package's notice and license.
