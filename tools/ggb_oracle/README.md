# GGB oracle harness (temporary)

The harness and the fixtures it produces are test-only. GeoGebra is Copyright (c)
GeoGebra GmbH and its test APIs are covered by the EUPL-1.2; see
[`THIRD_PARTY_NOTICES.md`](../../THIRD_PARTY_NOTICES.md) and
[`LICENSES/EUPL-1.2.txt`](../../LICENSES/EUPL-1.2.txt). Do not ship GeoGebra itself
with this project.

`GgbOracleTest.java` generates the semantic fixtures in
`tests/fixtures/ggb_oracle/` from the real GeoGebra interval path. It must be run
inside the GeoGebra source tree; never keep this file in that tree.

## Generate

```powershell
# 1. copy the harness into GGB (temporary)
copy tools\ggb_oracle\GgbOracleTest.java `
  D:\Projects\geogebra\source\shared\common-jre\src\test\java\org\geogebra\common\euclidian\plot\interval\

# 2. run it (from the GGB root)
cd D:\Projects\geogebra
.\gradlew.bat :shared:common-jre:test `
  --tests "org.geogebra.common.euclidian.plot.interval.GgbOracleTest"

# 3. remove it from the GGB tree
del source\shared\common-jre\src\test\java\org\geogebra\common\euclidian\plot\interval\GgbOracleTest.java
```

The harness writes one JSON file per case to
`D:/Projects/QMLMathPlot/tests/fixtures/ggb_oracle/`.

The baseline commit is `ae21d678407` (recorded in every fixture).

## What is captured

- `supported`: `IntervalFunctionSupport.isSupported` — the routing decision.
- `columns`: one per screen column, from `FunctionSampler` (the same sampler the
  real `IntervalPlotter` uses): the x interval and the `IntervalSet` topology
  (`EMPTY/CONNECTED/INVERTED/WHOLE/OVERFLOW`), with the payload bounds.
- `segments`: `IntervalPath` operations in screen coordinates, **without** the production
  plotter's `PLOT_MARGIN = 1` clip. This is the state-machine oracle; the plotter clip is a
  separate P2b layer.

The `EuclidianViewBounds` implementation uses the production mapping
(`toScreenCoordXd/Yd` are not identity), because the identity mock hides the
branch-reversal of `toScreenCoordYd`.

## CurvePlotter oracle

The same harness also writes `tests/fixtures/ggb_curve_plotter/` using GGB's real
`CurvePlotter` (`Gap.MOVE_TO`, the active view at 800x600) for the expressions the interval
gate rejects: the mixed tan/log expression, `x/(1+x^2)`, `x/sqrt(x^2)`, `x/abs(x)`,
`floor`, `sign`, `x*sin(x)`, `sin(x)+x`. The recorded points are **world** coordinates from
`GeoFunction.evaluateCurve`; the plotter maps them to screen when drawing.

## Notes

- The harness is a temporary test, not vendored GGB code.
- `exp(tan(x))` and dense-pole cases are recorded, but are not exact-acceptance
  targets; GGB's own behavior is the reference.
- Do not regenerate fixtures with a different GGB commit without updating
  `ggb_commit`/the baseline and reviewing the diff.
