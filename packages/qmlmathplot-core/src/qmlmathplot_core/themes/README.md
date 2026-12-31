# Vendored Matplotlib style sheets

Origin: [matplotlib](https://github.com/matplotlib/matplotlib), path
`lib/matplotlib/mpl-data/stylelib/<name>.mplstyle`, from branch `main` at commit
`4dd8b5c29a0cf54a4fcef5012ee3c54a26d252ce` (fetched 2026-10-08). The files are copied
verbatim; only line endings were normalised to LF.

They are Matplotlib's own style sheets, redistributed here under Matplotlib's BSD
license — see `LICENSE.matplotlib` in this directory.

They are shared by `qmlmathplot` (2-D) and `qmlmathplot3d` through
`qmlmathplot_core.themes`. Each package maps the parsed `rcParams` onto its own style
properties and ignores keys it does not recognise.

Dropping a custom `*.mplstyle` file into a package's own `themes/` directory makes it
selectable there by its file name (without the extension) and overrides a bundled sheet of
the same name; no registration step is needed.
