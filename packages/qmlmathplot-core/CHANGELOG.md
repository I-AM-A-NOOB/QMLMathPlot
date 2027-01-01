# Changelog

## 0.2.0 — 2027-01-02

This minor release supersedes the incorrectly numbered `0.1.1` patch release (identical
API; keep the older build yanked/superseded).

### Added
- `qmlmathplot_core.themes`: shared Matplotlib `.mplstyle` parser/converter and the vendored
  style sheets; `qmlmathplot` and `qmlmathplot3d` now keep only their property mappings and
  optional local override directories.
- `qmlmathplot_core.qtapp` and `qmlmathplot_core.offscreen`: lazy Qt application lifecycle
  helpers (`ensure_app`, `require_widget_app`, `launch_window`) and shared hidden-widget
  paint-wait/readback helpers used by both packages' launchers and offscreen exports.

## 0.1.0 — 2026-12-31

### Added
- Initial standalone release of the runtime shared by `qmlmathplot` and `qmlmathplot3d`:
  - `qmlmathplot_core.qsb`: QSB shader baking with source-hash cache and a hidden console
    child process on Windows;
  - `qmlmathplot_core.shaderbuild`: shader template assembly with recursive includes and
    placeholder checks;
  - `qmlmathplot_core.motion`: frame-time critically damped spring integration and
    duration-to-smoothing conversion shared by the 2D and 3D cameras.
