"""Model-layer unit tests: expression -> GLSL, shader sources, camera math, nice ticks.

No Qt widgets and no GPU: the camera is a plain QObject and the tick algorithm is pure, so
the whole view arithmetic is testable without a scene graph.
"""

import pytest
import sympy as sp
from PySide6.QtCore import Qt

from qmlmathplot import Camera, nice_ticks
from qmlmathplot.calc import model

X = sp.Symbol("x")


def test_func_glsl():
    """Small integer powers must be expanded into repeated multiplication (GLSL's
    pow(x, y) is undefined for x<0 and drivers often return NaN); sin/cos must be
    wrapped as SIN/COS (argument reduction, see the note in model)."""
    cases = [
        (X**2, "(x*x)"),
        (X**-2, "(1.0/(x*x))"),
        (X**9, "pow(x, 9.0)"),
        (sp.sin(X) / X, "SIN(x)/x"),
        (sp.exp(-X * X) * sp.sin(10 * X), "exp(-(x*x))*SIN(10*x)"),
    ]
    for expr, expected in cases:
        assert model.func_glsl(expr) == expected, expr


def test_func_glsl_renames_variable():
    assert model.func_glsl(sp.sin(1 / X), "u") == "SIN(1.0/u)"


def test_fractional_powers_use_the_real_branch():
    """``pow`` is undefined for a negative base; odd roots are real there."""
    assert "_real_pow" in model.func_glsl(X ** sp.Rational(1, 3))
    assert "pow(abs(x)" in model.func_glsl(X ** sp.Rational(2, 3))
    assert model.func_glsl(X ** sp.Rational(1, 3)).endswith("0.333333333)")
    assert model.domain_glsl(X ** sp.Rational(1, 3)) is None       # all reals
    assert model.domain_glsl(X ** sp.Rational(2, 3)) is None
    # Float exponents and sqrt take the nonnegative branch.
    assert model.domain_glsl(X**0.5) == "(x >= 0)"
    assert model.domain_glsl(sp.sqrt(X)) == "(x >= 0)"
    assert model.domain_glsl(X ** sp.Rational(-1, 3)) == "(x != 0)"


def test_dfunc_glsl():
    assert model.dfunc_glsl(sp.sin(1 / X)) == "-COS(1.0/x)/(x*x)"


def test_func_glsl_wraps_macro_parameter():
    """wrap=True prints the macro argument as (u): a macro is textual substitution,
    and without that layer of parentheses the meaning changes."""
    assert model.func_glsl(sp.sin(1 / X), "u", wrap=True) == "SIN(1.0/(u))"


def test_domain_analysis():
    """Domain conditions (where the function's value is defined at all)."""
    assert model.domain_glsl(sp.log(X)) == "(x > 0)"      # default symbol name
    assert model.domain_glsl(sp.log(X), "u") == "(u > 0)"
    assert model.domain_glsl(sp.sqrt(X)) == "(x >= 0)"
    assert model.domain_glsl(X**2) is None               # the whole domain


# --------------------------------------------------------------------------
# Nice ticks
# --------------------------------------------------------------------------


def test_nice_ticks_uses_nice_steps():
    assert nice_ticks(-6.0, 6.0) == [(-6.0, "-6"), (-4.0, "-4"), (-2.0, "-2"), (0.0, "0"),
                                     (2.0, "2"), (4.0, "4"), (6.0, "6")]
    # a step smaller than 1 gets the matching number of decimals in the label
    values = nice_ticks(0.0, 1.0)
    assert [value for value, _ in values] == pytest.approx([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    assert [label for _, label in values] == ["0.0", "0.2", "0.4", "0.6", "0.8", "1.0"]


def test_nice_ticks_covers_the_range_about_target_times():
    for lo, hi in ((-6.0, 6.0), (-2.0, 2.0), (-1e-4, 1e-4), (1000.0, 100000.0), (3.0, 3.7)):
        ticks = nice_ticks(lo, hi, target=8)
        assert all(lo - 1e-9 <= value <= hi + 1e-9 for value, _ in ticks)
        assert 2 <= len(ticks) <= 12
        assert [value for value, _ in ticks] == sorted(value for value, _ in ticks)


def test_nice_ticks_no_minus_zero_and_empty_ranges():
    assert all(label != "-0" for _, label in nice_ticks(-2.0, 2.0))
    assert (0.0, "0.0") in nice_ticks(-0.4, 0.4)
    assert "-0.0" not in [label for _, label in nice_ticks(-0.4, 0.4)]
    assert nice_ticks(5.0, 5.0) == []
    assert nice_ticks(1.0, 0.0) == []


# --------------------------------------------------------------------------
# Camera
# --------------------------------------------------------------------------

W, H = 900.0, 600.0


def _size(camera: Camera, width: float = W, height: float = H) -> None:
    camera.set_viewport(width, height)


def test_the_first_size_shows_the_home_x_range_with_square_units():
    """The home is the classic 12-wide view; the default aspect 1.0 expands y when the
    widget is taller than the home's 3:1 ratio, and never crops x."""
    for width, height in ((900.0, 600.0), (450.0, 300.0), (1500.0, 700.0)):
        camera = Camera()
        camera.set_viewport(width, height)
        xlim, ylim = camera.xlim, camera.ylim
        assert camera.aspect == 1.0
        assert (xlim.x(), xlim.y()) == pytest.approx((-6.0, 6.0))
        assert (ylim.x(), ylim.y()) == pytest.approx(
            (-height * camera.scale_x / 2.0, height * camera.scale_x / 2.0)
        )
        assert camera.zoom == pytest.approx(12.0 / width)
        assert camera.scale_y == pytest.approx(camera.scale_x)


def test_resize_keeps_the_scale_and_shows_more_canvas():
    camera = Camera()
    _size(camera)
    zoom, scale_y = camera.zoom, camera.scale_y
    camera.set_viewport(1800.0, 600.0)
    assert camera.zoom == zoom                      # nothing zooms while a splitter is dragged
    assert camera.scale_y == scale_y
    assert (camera.xlim.x(), camera.xlim.y()) == pytest.approx((-12.0, 12.0))
    assert (camera.ylim.x(), camera.ylim.y()) == pytest.approx((-4.0, 4.0))


def test_a_configured_camera_is_not_overridden_by_the_first_report():
    camera = Camera()
    camera.zoom = 0.5
    camera.centre = (3.0, 1.0)
    camera.set_viewport(W, H)
    assert camera.zoom == 0.5
    assert (camera.centre.x(), camera.centre.y()) == pytest.approx((3.0, 1.0))


def test_zoom_by_is_anchored_and_reversible():
    camera = Camera()
    _size(camera)
    anchor = (0.25, 0.75)
    xlim, ylim = camera.xlim, camera.ylim
    world = (xlim.x() + (xlim.y() - xlim.x()) * anchor[0],
             ylim.y() - (ylim.y() - ylim.x()) * anchor[1])

    camera.zoom_by(120.0, *anchor, W, H)
    new_xlim, new_ylim = camera.xlim, camera.ylim
    assert new_xlim.y() - new_xlim.x() == pytest.approx((xlim.y() - xlim.x()) * 0.9)
    # the world point under the cursor did not move
    moved = (new_xlim.x() + (new_xlim.y() - new_xlim.x()) * anchor[0],
             new_ylim.y() - (new_ylim.y() - new_ylim.x()) * anchor[1])
    assert moved == pytest.approx(world)

    camera.zoom_by(-120.0, *anchor, W, H)
    assert (camera.xlim.x(), camera.xlim.y()) == pytest.approx((xlim.x(), xlim.y()))
    assert (camera.ylim.x(), camera.ylim.y()) == pytest.approx((ylim.x(), ylim.y()))


def test_zoom_at_is_anchored_and_reversible():
    """The pinch primitive: an arbitrary factor, the world point under (u, v) fixed."""
    camera = Camera()
    _size(camera)
    anchor = (0.25, 0.75)
    xlim, ylim = camera.xlim, camera.ylim
    world = (xlim.x() + (xlim.y() - xlim.x()) * anchor[0],
             ylim.y() - (ylim.y() - ylim.x()) * anchor[1])

    camera.zoom_at(0.5, *anchor, W, H)              # twice as wide (zoom out)
    new_xlim, new_ylim = camera.xlim, camera.ylim
    assert new_xlim.y() - new_xlim.x() == pytest.approx((xlim.y() - xlim.x()) * 2.0)
    moved = (new_xlim.x() + (new_xlim.y() - new_xlim.x()) * anchor[0],
             new_ylim.y() - (new_ylim.y() - new_ylim.x()) * anchor[1])
    assert moved == pytest.approx(world)

    camera.zoom_at(2.0, *anchor, W, H)
    assert (camera.xlim.x(), camera.xlim.y()) == pytest.approx((xlim.x(), xlim.y()))
    assert (camera.ylim.x(), camera.ylim.y()) == pytest.approx((ylim.x(), ylim.y()))


def test_shortcut_properties_and_matching():
    """Defaults match real key events (Shift+= reports Key_Plus), and rebinding changes both
    the match and the notify signal QML bindings depend on."""
    camera = Camera()
    bindings = camera.input
    assert bindings.panLeftShortcut == "Left"
    assert bindings.zoomInShortcut == "+|="
    assert bindings.zoomOutShortcut == "-|_"
    assert bindings.matches(Qt.Key_Left.value, 0, bindings.panLeftShortcut)
    assert bindings.matches(Qt.Key_Plus.value, Qt.ShiftModifier.value,
                            bindings.zoomInShortcut)
    assert bindings.matches(Qt.Key_Equal.value, 0, bindings.zoomInShortcut)
    assert bindings.matches(Qt.Key_Minus.value, 0, bindings.zoomOutShortcut)
    assert not bindings.matches(Qt.Key_Right.value, 0, bindings.panLeftShortcut)
    assert not bindings.matches(Qt.Key_Plus.value, 0, "")       # empty disables

    seen = 0

    def note() -> None:
        nonlocal seen
        seen += 1

    bindings.shortcutsChanged.connect(note)
    meta = bindings.metaObject()
    index = meta.indexOfProperty("panLeftShortcut")
    assert index >= 0 and meta.property(index).notifySignal().isValid()
    bindings.panLeftShortcut = "A"
    assert seen == 1 and bindings.panLeftShortcut == "A"
    bindings.panLeftShortcut = "A"                     # idempotent
    assert seen == 1
    assert bindings.matches(Qt.Key_A.value, 0, bindings.panLeftShortcut)
    assert not bindings.matches(Qt.Key_A.value, Qt.ShiftModifier.value,
                                bindings.panLeftShortcut)

    bindings.zoomInShortcut = "Ctrl+="
    assert bindings.matches(Qt.Key_Equal.value, Qt.ControlModifier.value,
                            bindings.zoomInShortcut)
    assert not bindings.matches(Qt.Key_Equal.value, 0, bindings.zoomInShortcut)

    bindings.keyPanStep = 0.25
    assert bindings.keyPanStep == 0.25
    with pytest.raises(ValueError):
        bindings.keyPanStep = 0.0
    with pytest.raises(ValueError):
        camera.animationDuration = -1


def test_pan_pixels_is_one_to_one_with_the_cursor():
    camera = Camera()
    _size(camera)
    camera.pan_pixels(-450.0, 300.0)                # half the width right, half the height down
    xlim, ylim = camera.xlim, camera.ylim
    assert (xlim.x(), xlim.y()) == pytest.approx((0.0, 12.0))   # content follows the cursor
    assert (ylim.x(), ylim.y()) == pytest.approx((0.0, 8.0))


def test_toggles_and_zero_deltas_do_nothing():
    camera = Camera()
    _size(camera)
    before = (camera.xlim.x(), camera.xlim.y(), camera.ylim.x(), camera.ylim.y(), camera.zoom)
    camera.zoom_by(0.0, 0.5, 0.5, W, H)
    camera.pan_pixels(0.0, 0.0)
    camera.zoomEnabled = False
    camera.zoom_by(120.0, 0.5, 0.5, W, H)
    camera.panEnabled = False
    camera.pan_pixels(10.0, 10.0)
    assert (camera.xlim.x(), camera.xlim.y(), camera.ylim.x(), camera.ylim.y(),
            camera.zoom) == before
    assert camera.zoomStep == 0.9                   # one notch = 10%
    with pytest.raises(ValueError):
        camera.zoomStep = 1.5


def test_aspect_expands_and_never_crops():
    """A numeric aspect may only *add* canvas: the new view contains the old one."""
    camera = Camera()
    _size(camera)
    x_before, y_before = camera.xlim, camera.ylim
    for aspect in (1.0, 2.0, 0.5, 3.0):
        camera.aspect = aspect
        xlim, ylim = camera.xlim, camera.ylim
        assert xlim.x() <= x_before.x() + 1e-9 and xlim.y() >= x_before.y() - 1e-9
        assert ylim.x() <= y_before.x() + 1e-9 and ylim.y() >= y_before.y() - 1e-9
        # the requested ratio really holds: pixels per y-unit / pixels per x-unit
        assert camera.scale_x / camera.scale_y == pytest.approx(aspect)
    camera.aspect = 1.0
    assert camera.scale_x == pytest.approx(camera.scale_y)      # square units


def test_aspect_is_numeric_and_rejects_strings():
    """The aspect is always a positive number; the old ``"auto"`` mode is gone."""
    camera = Camera()
    _size(camera)
    assert camera.aspect == 1.0
    assert camera.scale_x == pytest.approx(camera.scale_y)
    camera.aspect = 2.0
    assert camera.scale_x / camera.scale_y == pytest.approx(2.0)
    with pytest.raises(ValueError):
        camera.aspect = "auto"
    with pytest.raises(ValueError):
        camera.aspect = "square"
    assert camera.aspect == 2.0, "an invalid aspect must not change the current one"


def test_xlim_and_ylim_move_the_camera_and_keep_the_ratio():
    camera = Camera()
    _size(camera)
    camera.xlim = (-1.0, 1.0)                       # square units: y spans 600/900 of x
    assert (camera.xlim.x(), camera.xlim.y()) == pytest.approx((-1.0, 1.0))
    assert (camera.ylim.x(), camera.ylim.y()) == pytest.approx((-2.0 / 3.0, 2.0 / 3.0))
    camera.ylim = (-3.0, 3.0)                       # the requested y range resizes x
    assert (camera.ylim.x(), camera.ylim.y()) == pytest.approx((-3.0, 3.0))
    assert (camera.xlim.x(), camera.xlim.y()) == pytest.approx((-4.5, 4.5))


def test_ticks_are_computed_once_and_only_change_with_the_tick_set():
    """A small pan keeps the same nice numbers: the cache returns the same lists and
    ``ticksChanged`` stays quiet (QML would otherwise rebuild both Repeaters per frame)."""
    camera = Camera()
    _size(camera)
    camera.xlim = (-7.0, 7.0)                                 # ticks sit inside the edges,
    camera.ylim = (-3.0, 3.0)                                 # so a small pan keeps them
    ticks_x, ticks_y = camera.tick_values()
    assert camera.tick_values()[0] is ticks_x                 # one computation, shared
    assert camera.tick_values()[1] is ticks_y

    seen = 0

    def note() -> None:
        nonlocal seen
        seen += 1

    camera.ticksChanged.connect(note)
    camera.pan_pixels(1.0, 0.0)                               # one pixel: same labels
    assert camera.tick_values() == (ticks_x, ticks_y)
    assert seen == 0, "an unchanged tick set must not rebuild the tick models"

    camera.pan_pixels(900.0, 0.0)                             # a whole viewport: new labels
    assert seen == 1
    assert camera.tick_values() != (ticks_x, ticks_y)


def test_reset_returns_to_the_home_view_and_keeps_the_aspect():
    camera = Camera()
    _size(camera)
    camera.aspect = 1.0
    camera.pan_pixels(120.0, 30.0)
    camera.zoom_by(240.0, 0.5, 0.5, W, H)
    camera.reset()
    assert (camera.xlim.x(), camera.xlim.y()) == pytest.approx((-6.0, 6.0))
    assert camera.aspect == 1.0                     # the configuration survives a reset
    assert camera.scale_x == pytest.approx(camera.scale_y)
    assert camera.zoom == pytest.approx(12.0 / W)


def test_ticks_follow_the_view():
    camera = Camera()
    _size(camera)
    ticks_x, ticks_y = camera.tick_values()
    assert [value for value, _ in ticks_x] == pytest.approx([-6.0, -4.0, -2.0, 0.0, 2.0, 4.0, 6.0])
    assert [label for _, label in ticks_y][:2] == ["-4", "-3"]
    camera.zoom_by(600.0, 0.5, 0.5, W, H)          # 5 notches in: the range shrinks
    assert camera.ticks_x[0][0] > -6.0
    assert camera.ticks_y[-1][0] < 4.0


def test_signals_fire_on_real_changes_only():
    camera = Camera()
    seen = {"view": 0, "ticks": 0, "aspect": 0}
    camera.viewChanged.connect(lambda: seen.__setitem__("view", seen["view"] + 1))
    camera.ticksChanged.connect(lambda: seen.__setitem__("ticks", seen["ticks"] + 1))
    camera.aspectChanged.connect(lambda: seen.__setitem__("aspect", seen["aspect"] + 1))

    _size(camera)
    assert seen == {"view": 1, "ticks": 1, "aspect": 0}
    _size(camera)                                    # same size: nothing to report
    assert seen == {"view": 1, "ticks": 1, "aspect": 0}
    camera.zoom_by(120.0, 0.5, 0.5, W, H)
    assert seen == {"view": 2, "ticks": 2, "aspect": 0}
    camera.aspect = 2.0
    assert seen == {"view": 4, "ticks": 3, "aspect": 1}
    camera.aspect = 2.0                              # idempotent
    assert seen == {"view": 4, "ticks": 3, "aspect": 1}


def test_the_renderer_policy_is_capability_based_not_a_string_list():
    """The compute path is chosen by interval support + topology class, not by spelling.

    `1/x` and `sin(1/x)` are the cases the old `("tan(x)", "log(x)")` whitelist sent to the
    fragment fallback even though their interval topology is well defined.
    """
    from qmlmathplot.calc.interval import compute_supported as path_compute_supported

    for expression in ("tan(x)", "tan(2*x)", "log(x)", "log(1+x)", "1/x", "sin(1/x)",
                       "x**2", "sin(x)", "x**(1/3)"):
        assert path_compute_supported(sp.sympify(expression)), expression
    # GGB's gate is one function-variable occurrence, not a quotient heuristic: a
    # two-x expression goes to the sampled plotter; floor/sign are unsupported operations.
    for expression in ("x/sqrt(x**2)", "x/(1+x**2)", "floor(x)", "sign(x)"):
        assert not path_compute_supported(sp.sympify(expression)), expression
    assert path_compute_supported(sp.sympify("1/(1+x**2)**2"))


def test_the_interval_library_is_trimmed_to_the_functions_the_expression_uses():
    """Every compute shader used to embed the whole library; the trim keeps only the
    dependency closure, which matters for the D3D11 compile at pipeline creation."""
    from qmlmathplot.calc.interval import INTERVAL_LIB, interval_glsl, interval_lib_for

    sine = interval_lib_for(interval_glsl(sp.sin(X)))
    square = interval_lib_for(interval_glsl(sp.Symbol("x") ** 2))
    assert "i_sin(" in sine and "i_tan(" not in sine
    assert "i_pow_int(" in square and "i_sin(" not in square
    assert len(sine) < len(INTERVAL_LIB) // 3


def test_compute_source_accepts_a_parsed_expression(monkeypatch):
    """`Curve` already parsed the expression; the RHI must not sympify the string again."""
    from qmlmathplot.calc.ggb_compute import path_compute_source

    calls: list[object] = []
    real = sp.sympify

    def counting(value, *args, **kwargs):
        calls.append(value)
        return real(value, *args, **kwargs)

    monkeypatch.setattr(sp, "sympify", counting)
    path_compute_source(sp.sin(sp.Symbol("x")))
    assert calls == [], "a parsed Expr must reach the generator without parsing"


def test_the_interval_gate_is_ggbs_single_variable_rule():
    """GGB rejects every expression with more than one x occurrence, whatever its poles."""
    x = sp.Symbol("x")
    mixed = -x**2 / 2 + x * sp.tan(x) - sp.log(1 / sp.cos(x) ** 2) / 2
    from qmlmathplot.calc.interval import compute_supported

    assert not compute_supported(mixed)
    assert not compute_supported(x / sp.sqrt(x**2))
    assert not compute_supported(x / (1 + x**2))
    assert compute_supported(1 / (1 + x**2) ** 2)
