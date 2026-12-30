// Qt Quick 3D explorer: a small interactive surface workbench.
// Toolbar: expression, presets, tolerance/depth, reset view.
// View: drag to orbit, wheel to zoom at the cursor. The 3D scene uses the adaptive CPU mesh uploaded
// through QQuick3DGeometry; the log pane and controls exercise a real Qt Quick layout.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick3D

ApplicationWindow {
    id: window
    width: 1280
    height: 800
    visible: true
    title: "QMLMathPlot3D — adaptive surface explorer"
    color: explorer.backgroundColor

    readonly property var surfaceSamples: [
        "sin(x) * cos(y)",
        "x*x - y*y",
        "exp(-(x*x + y*y) / 4)",
        "sin(sqrt(x*x + y*y))",
        "abs(x) + abs(y)",
        "x*y / 4"
    ]
    readonly property var implicitSamples: [
        "x*x + y*y + z*z - 1",
        "x*x/4 + y*y/4 + z*z - 1",
        "x*x - y*y - z*z",
        "x*x + y*y - z*z",
        "x*x + x*y + y*y + z*z - 1"
    ]
    readonly property var parametricSamples: [
        "(2 + cos(v)) * cos(u), (2 + cos(v)) * sin(u), sin(v)",
        "cos(u) * cos(v), sin(u) * cos(v), sin(v)",
        "cos(u), sin(u), v",
        "u * cos(v), u * sin(v), u"
    ]
    readonly property var curveSamples: [
        "cos(t), sin(t), t / 3",
        "cos(t), sin(t), 0.3*t",
        "sin(3*t), cos(3*t), t / 4",
        "cos(t), sin(2*t), sin(3*t)"
    ]
    readonly property var circleSamples: ["1", "2", "3"]
    readonly property var ellipseSamples: ["2, 1", "3, 1", "1, 2"]
    readonly property var hyperbolaSamples: ["1, 1", "2, 1", "1, 2"]
    readonly property var parabolaSamples: ["1", "2", "0.5"]
    readonly property var activeSamples:
        explorer.mode === "implicit" ? implicitSamples
        : explorer.mode === "parametric" ? parametricSamples
        : explorer.mode === "curve" ? curveSamples
        : explorer.mode === "circle" ? circleSamples
        : explorer.mode === "ellipse" ? ellipseSamples
        : explorer.mode === "hyperbola" ? hyperbolaSamples
        : explorer.mode === "parabola" ? parabolaSamples : surfaceSamples

    // Orbit camera in scene space (QtQuick3D is Y-up).
    property real yaw: 28.0
    property real pitch: 24.0
    property real distance: 9.0
    property real targetDistance: 9.0
    property bool cameraDirty: false
    // Pan target in QtQuick3D scene space; 0 is the world origin.
    property real targetX: 0.0
    property real targetY: 0.0
    property real targetZ: 0.0
    // Goals eased by zoomTimer; wheel zoom moves the target as well as the distance so the
    // point under the cursor stays fixed (matching QMLMathPlot 2D wheel zoom).
    property real targetGoalX: 0.0
    property real targetGoalY: 0.0
    property real targetGoalZ: 0.0

    // Wheel zoom is unbounded apart from a numeric guard against 0/overflow.  Deep
    // zooms intentionally become undersampled rather than blocking the camera.
    function zoomBy(factor, anchorU, anchorV) {
        var baseDistance = targetDistance;
        var next = baseDistance * factor;
        if (!isFinite(next) || next <= 0)
            return;
        next = Math.max(1e-6, Math.min(1e6, next));
        var actualFactor = next / baseDistance;
        if (anchorU !== undefined && anchorV !== undefined) {
            // Keep the world point under the cursor on the same screen ray.  At the
            // target depth the cursor's world offset from the target scales with
            // distance, so moving the target by (1 - factor) * offset compensates.
            var halfH = baseDistance * Math.tan(22.5 * Math.PI / 180);
            var aspect = Math.max(1, view3d.width) / Math.max(1, view3d.height);
            var ux = (anchorU - 0.5) * 2.0;
            var uy = (0.5 - anchorV) * 2.0;
            var r = cameraRight();
            var u = cameraUp();
            var ox = ux * halfH * aspect * r[0] + uy * halfH * u[0];
            var oy = ux * halfH * aspect * r[1] + uy * halfH * u[1];
            var oz = ux * halfH * aspect * r[2] + uy * halfH * u[2];
            var shift = 1.0 - actualFactor;
            targetGoalX += shift * ox;
            targetGoalY += shift * oy;
            targetGoalZ += shift * oz;
        }
        targetDistance = next;
    }
    function stopZoom() {
        targetDistance = window.distance;
        targetGoalX = window.targetX;
        targetGoalY = window.targetY;
        targetGoalZ = window.targetZ;
    }

    function cameraX() { return distance * Math.cos(pitch * Math.PI / 180) * Math.sin(yaw * Math.PI / 180); }
    function cameraY() { return distance * Math.sin(pitch * Math.PI / 180); }
    function cameraZ() { return distance * Math.cos(pitch * Math.PI / 180) * Math.cos(yaw * Math.PI / 180); }
    function worldPerPixel() {
        return 2.0 * distance * Math.tan(22.5 * Math.PI / 180) / Math.max(1, view3d.height);
    }
    function cameraRight() {
        var y = yaw * Math.PI / 180;
        return [Math.cos(y), 0.0, -Math.sin(y)];
    }
    function cameraUp() {
        var y = yaw * Math.PI / 180;
        var p = pitch * Math.PI / 180;
        return [-Math.sin(y) * Math.sin(p), Math.cos(p), Math.cos(y) * Math.sin(p)];
    }
    // Drag pans the visible content with the mouse (grab-the-scene, like 2D pan).
    function panBy(dx, dy) {
        var wpp = worldPerPixel();
        var r = cameraRight();
        var u = cameraUp();
        var mx = -dx * wpp * r[0] + dy * wpp * u[0];
        var my = -dx * wpp * r[1] + dy * wpp * u[1];
        var mz = -dx * wpp * r[2] + dy * wpp * u[2];
        targetX += mx; targetY += my; targetZ += mz;
        targetGoalX += mx; targetGoalY += my; targetGoalZ += mz;
        cameraMoved();
    }
    // Arrow keys move the view (camera target) in the pressed screen direction.
    function panView(dx, dy) {
        var wpp = worldPerPixel();
        var r = cameraRight();
        var u = cameraUp();
        var mx = dx * wpp * r[0] + dy * wpp * u[0];
        var my = dx * wpp * r[1] + dy * wpp * u[1];
        var mz = dx * wpp * r[2] + dy * wpp * u[2];
        targetX += mx; targetY += my; targetZ += mz;
        targetGoalX += mx; targetGoalY += my; targetGoalZ += mz;
        cameraMoved();
    }
    function resetView() {
        window.stopZoom();
        window.targetX = 0; window.targetY = 0; window.targetZ = 0;
        window.targetGoalX = 0; window.targetGoalY = 0; window.targetGoalZ = 0;
        window.yaw = 28; window.pitch = 24;
        window.distance = explorer.cameraDistance;
        window.targetDistance = window.distance;
    }

    function logLine(text) {
        log.text += text + "\n";
    }

    function boundText(value) {
        // QVariant None arrives in QML as undefined (not null); render it as an empty
        // field so the placeholder marks the default instead of the literal "undefined".
        return (value === null || value === undefined) ? "" : String(value);
    }

    function draw() {
        // GGB Curve() always carries an explicit parameter interval; the two fields are
        // optional in this demo (undefined = bounded auto range).  Parametric surfaces
        // likewise carry explicit u/v intervals (blank = default ±π).
        if (explorer.mode === "curve")
            explorer.drawInput(expressionField.text, tMinField.text, tMaxField.text);
        else if (explorer.mode === "parametric")
            explorer.drawParametricInput(expressionField.text, uMinField.text, uMaxField.text,
                                         vMinField.text, vMaxField.text);
        else
            explorer.setExpression(expressionField.text);
        window.updateStatus();
    }

    function updateStatus() {
        statusLabel.text = "vertices " + explorer.vertices
                + " · triangles " + explorer.triangles
                + " · build " + explorer.buildMs.toFixed(1) + " ms"
                + " · range ±" + explorer.range
                + "  (left drag orbit · shift/right drag pan · wheel/+- zoom · arrows pan · Home/R reset)";
    }

    Component.onCompleted: {
        modeBox.currentIndex = 0;
        expressionField.text = explorer.expression;
        toleranceSlider.value = explorer.tolerance;
        depthSpin.value = explorer.maxDepth;
        resolutionSpin.value = explorer.resolution;
        window.distance = explorer.cameraDistance;
        window.targetDistance = window.distance;
        cameraMoved();
        viewMouse.forceActiveFocus();
        window.updateStatus();
    }

    Connections {
        target: explorer
        function onCameraDistanceChanged() {
            window.distance = explorer.cameraDistance;
            window.targetDistance = window.distance;
            window.targetGoalX = window.targetX;
            window.targetGoalY = window.targetY;
            window.targetGoalZ = window.targetZ;
        }
    }

    function cameraMoved() {
        cameraDirty = true;
        refineTimer.restart();
    }
    // Live range + incremental surface refresh (~60 Hz) while orbiting/zooming: axes,
    // ticks and labels follow the camera; the full mesh refines after the gesture stops.
    // Rotation does not rebuild the surface at all.
    Timer {
        id: liveCameraTimer
        interval: 16
        repeat: true
        running: window.cameraDirty
        onTriggered: explorer.setView(window.yaw, window.pitch, window.distance,
                                        view3d.width, view3d.height, true,
                                        window.targetX, window.targetY, window.targetZ)
    }
    // Once the gesture stops, refine the adaptive surface/curve for the final camera.
    Timer {
        id: refineTimer
        interval: 30
        repeat: false
        onTriggered: {
            window.cameraDirty = false;
            explorer.setView(window.yaw, window.pitch, window.distance,
                               view3d.width, view3d.height, false,
                               window.targetX, window.targetY, window.targetZ);
        }
    }
    onYawChanged: cameraMoved()
    onPitchChanged: cameraMoved()
    onDistanceChanged: cameraMoved()
    onTargetXChanged: cameraMoved()
    onTargetYChanged: cameraMoved()
    onTargetZChanged: cameraMoved()

    // Exponential approach with tau ~50 ms: ~95% in 200 ms, independent of wheel speed.
    Timer {
        id: zoomTimer
        objectName: "zoomTimer"
        interval: 16
        repeat: true
        running: Math.abs(window.targetDistance - window.distance) > 0.0005
                 || Math.abs(window.targetGoalX - window.targetX) > 1e-6
                 || Math.abs(window.targetGoalY - window.targetY) > 1e-6
                 || Math.abs(window.targetGoalZ - window.targetZ) > 1e-6
        onTriggered: {
            const dDist = window.targetDistance - window.distance;
            if (Math.abs(dDist) < 0.002)
                window.distance = window.targetDistance;
            else
                window.distance += dDist * 0.28;
            const dx = window.targetGoalX - window.targetX;
            const dy = window.targetGoalY - window.targetY;
            const dz = window.targetGoalZ - window.targetZ;
            if (Math.abs(dx) + Math.abs(dy) + Math.abs(dz) < 1e-5) {
                window.targetX = window.targetGoalX;
                window.targetY = window.targetGoalY;
                window.targetZ = window.targetGoalZ;
            } else {
                window.targetX += dx * 0.28;
                window.targetY += dy * 0.28;
                window.targetZ += dz * 0.28;
            }
        }
    }

    header: ToolBar {
        RowLayout {
            anchors.fill: parent
            Label { text: "theme" }
            ComboBox {
                id: themeBox
                objectName: "themeBox"
                model: explorer.availableThemes
                currentIndex: Math.max(0, explorer.availableThemes.indexOf(explorer.theme))
                Layout.preferredWidth: 150
                onActivated: {
                    explorer.setTheme(currentText);
                    window.updateStatus();
                }
            }
            ComboBox {
                id: modeBox
                objectName: "modeBox"
                model: [
                    { text: "z = f(x,y)", value: "surface" },
                    { text: "F(x,y,z) = 0", value: "implicit" },
                    { text: "surface (u,v -> x,y,z)", value: "parametric" },
                    { text: "curve (t -> x,y,z)", value: "curve" },
                    { text: "circle (analytic)", value: "circle" },
                    { text: "ellipse (analytic)", value: "ellipse" },
                    { text: "hyperbola (analytic)", value: "hyperbola" },
                    { text: "parabola (analytic)", value: "parabola" }
                ]
                textRole: "text"
                valueRole: "value"
                onActivated: {
                    explorer.setMode(currentValue);
                    expressionField.text = explorer.expression;
                    window.updateStatus();
                }
            }
            Label { text: explorer.mode === "implicit" ? "F ="
                    : explorer.mode === "parametric" ? "x,y,z ="
                    : explorer.mode === "circle" ? "r ="
                    : explorer.mode === "ellipse" ? "a, b ="
                    : explorer.mode === "hyperbola" ? "a, b ="
                    : explorer.mode === "parabola" ? "p ="
                    : explorer.mode === "curve" ? "curve =" : "z =" }
            TextField {
                id: expressionField
                objectName: "expressionField"
                Layout.fillWidth: true
                placeholderText: explorer.mode === "implicit"
                    ? "x,y,z expression: x*x + y*y + z*z - 1 …"
                    : explorer.mode === "parametric"
                    ? "x(u,v), y(u,v), z(u,v): (2 + cos(v))*cos(u), …"
                    : explorer.mode === "curve"
                    ? "x(t), y(t), z(t): cos(t), sin(t), t / 3 …"
                    : explorer.mode === "circle"
                    ? "radius: 2"
                    : explorer.mode === "ellipse"
                    ? "a, b: 2, 1"
                    : explorer.mode === "hyperbola"
                    ? "a, b: 1, 1"
                    : explorer.mode === "parabola"
                    ? "p: 1"
                    : "x,y expression: sin(x)*cos(y) …"
                onAccepted: window.draw()
            }
            Label { text: "t ∈"; visible: explorer.mode === "curve" }
            TextField {
                id: tMinField
                objectName: "curveTMinField"
                visible: explorer.mode === "curve"
                Layout.preferredWidth: 72
                placeholderText: "undefined"
                text: window.boundText(explorer.curveTMin)
                onAccepted: window.draw()
            }
            TextField {
                id: tMaxField
                objectName: "curveTMaxField"
                visible: explorer.mode === "curve"
                Layout.preferredWidth: 72
                placeholderText: "undefined"
                text: window.boundText(explorer.curveTMax)
                onAccepted: window.draw()
            }
            Label { text: "u ∈"; visible: explorer.mode === "parametric" }
            TextField {
                id: uMinField
                objectName: "paramUMinField"
                visible: explorer.mode === "parametric"
                Layout.preferredWidth: 56
                placeholderText: "-π"
                text: window.boundText(explorer.paramUMin)
                onAccepted: window.draw()
            }
            TextField {
                id: uMaxField
                objectName: "paramUMaxField"
                visible: explorer.mode === "parametric"
                Layout.preferredWidth: 56
                placeholderText: "π"
                text: window.boundText(explorer.paramUMax)
                onAccepted: window.draw()
            }
            Label { text: "v ∈"; visible: explorer.mode === "parametric" }
            TextField {
                id: vMinField
                objectName: "paramVMinField"
                visible: explorer.mode === "parametric"
                Layout.preferredWidth: 56
                placeholderText: "-π"
                text: window.boundText(explorer.paramVMin)
                onAccepted: window.draw()
            }
            TextField {
                id: vMaxField
                objectName: "paramVMaxField"
                visible: explorer.mode === "parametric"
                Layout.preferredWidth: 56
                placeholderText: "π"
                text: window.boundText(explorer.paramVMax)
                onAccepted: window.draw()
            }
            Button { text: "Draw"; onClicked: window.draw() }
            ComboBox {
                id: sampleBox
                model: window.activeSamples
                onActivated: {
                    expressionField.text = window.activeSamples[currentIndex];
                    window.draw();
                }
            }
            Label { text: "max px err"; visible: explorer.mode === "surface" || explorer.mode === "parametric" }
            Slider {
                id: toleranceSlider
                objectName: "toleranceSlider"
                visible: explorer.mode === "surface" || explorer.mode === "parametric"
                Layout.preferredWidth: 120
                from: 0.5; to: 5.0; stepSize: 0.1; value: explorer.tolerance
                onMoved: {
                    explorer.tolerance = value;
                    explorer.rebuild();
                    window.updateStatus();
                }
            }
            Label { text: "max depth"; visible: explorer.mode === "surface" || explorer.mode === "parametric" }
            SpinBox {
                id: depthSpin
                objectName: "depthSpin"
                visible: explorer.mode === "surface" || explorer.mode === "parametric"
                from: 1; to: 9; value: explorer.maxDepth
                onValueModified: {
                    explorer.maxDepth = value;
                    explorer.rebuild();
                    window.updateStatus();
                }
            }
            Label { text: "max cells"; visible: explorer.mode === "implicit" }
            SpinBox {
                id: resolutionSpin
                objectName: "resolutionSpin"
                visible: explorer.mode === "implicit"
                from: 8; to: 25; value: explorer.resolution
                onValueModified: {
                    explorer.resolution = value;
                    explorer.rebuild();
                    window.updateStatus();
                }
            }
            CheckBox {
                id: wireframeCheck
                objectName: "wireframeCheck"
                visible: explorer.mode === "implicit" || explorer.mode === "surface"
                        || explorer.mode === "parametric"
                text: "wireframe"
                checked: explorer.wireframeVisible
                onToggled: explorer.wireframeVisible = checked
            }
            Button {
                text: "Reset view"
                onClicked: {
                    window.resetView();
                }
            }
            Label { id: errorLabel; color: "#ff8080"; text: explorer.error }
        }
    }

    SplitView {
        anchors.fill: parent
        orientation: Qt.Horizontal

        Item {
            SplitView.preferredWidth: 900
            SplitView.fillHeight: true

            View3D {
                id: view3d
                objectName: "view3d"
                anchors.fill: parent
                camera: camera
                onWidthChanged: cameraMoved()
                onHeightChanged: cameraMoved()
                environment: SceneEnvironment {
                    clearColor: explorer.backgroundColor
                    backgroundMode: SceneEnvironment.Color
                    antialiasingMode: SceneEnvironment.MSAA
                    antialiasingQuality: SceneEnvironment.High
                }
                PerspectiveCamera {
                    id: camera
                    position: Qt.vector3d(window.targetX + window.cameraX(),
                                          window.targetY + window.cameraY(),
                                          window.targetZ + window.cameraZ())
                    eulerRotation.x: -window.pitch
                    eulerRotation.y: window.yaw
                    clipNear: Math.max(1e-7, window.distance * 1e-4)
                    clipFar: Math.max(100.0, window.distance * 1e4)
                    fieldOfView: 45

                    // Natural inspection light: a headlight follows the camera and lights
                    // whichever side is visible using that side's own normal. No fake
                    // opposite-direction fill is needed for the underside.
                    DirectionalLight {
                        brightness: 0.75
                    }
                }
                // A fixed key keeps the curvature readable while the camera orbits.
                DirectionalLight {
                    rotation: Qt.quaternion(0.88111955, -0.27781591, 0.36497170, 0.11507513)
                    brightness: 0.55
                }
                Model {
                    geometry: backendGridGeometry
                    visible: explorer.gridVisible
                    materials: PrincipledMaterial {
                        baseColor: explorer.gridColor
                        opacity: explorer.gridAlpha
                        lighting: PrincipledMaterial.NoLighting
                        roughness: 1.0
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }

                Model {
                    geometry: backendAxisXTicksGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.tickColor
                        lighting: PrincipledMaterial.NoLighting
                        roughness: 0.8
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }
                Model {
                    geometry: backendAxisYTicksGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.tickColor
                        lighting: PrincipledMaterial.NoLighting
                        roughness: 0.8
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }
                Model {
                    geometry: backendAxisZTicksGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.tickColor
                        lighting: PrincipledMaterial.NoLighting
                        roughness: 0.8
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }
                Model {
                    geometry: backendAxisXGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.axisColor
                        lighting: PrincipledMaterial.NoLighting
                        roughness: 0.8
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }
                Model {
                    geometry: backendAxisYGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.axisColor
                        lighting: PrincipledMaterial.NoLighting
                        roughness: 0.8
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }
                Model {
                    geometry: backendAxisZGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.axisColor
                        lighting: PrincipledMaterial.NoLighting
                        roughness: 0.8
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }
                Model {
                    geometry: backendGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.objectColor
                        roughness: 0.6
                    }
                }
                Model {
                    geometry: backendWireGeometry
                    visible: explorer.wireframeVisible
                    materials: CustomMaterial {
                        shadingMode: CustomMaterial.Unshaded
                        property color tint: explorer.wireColor
                        property real alpha: explorer.wireOpacity
                        property real depthBias: 0.0000001
                        vertexShader: "wire.vert"
                        fragmentShader: "wire.frag"
                        sourceBlend: CustomMaterial.SrcAlpha
                        destinationBlend: CustomMaterial.OneMinusSrcAlpha
                    }
                }
            }

            MouseArea {
                id: viewMouse
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                focus: true
                property real pressX: 0
                property real pressY: 0
                property real lastX: 0
                property real lastY: 0
                property real pressYaw: 0
                property real pressPitch: 0
                property bool panning: false
                onPressed: function(mouse) {
                    forceActiveFocus();
                    window.stopZoom();
                    pressX = mouse.x; pressY = mouse.y;
                    lastX = mouse.x; lastY = mouse.y;
                    pressYaw = window.yaw; pressPitch = window.pitch;
                    panning = mouse.button === Qt.RightButton
                              || (mouse.modifiers & Qt.ShiftModifier) !== 0;
                }
                onPositionChanged: function(mouse) {
                    if (!pressed) return;
                    if (panning) {
                        window.panBy(mouse.x - lastX, mouse.y - lastY);
                        lastX = mouse.x; lastY = mouse.y;
                        return;
                    }
                    // Grab-the-scene orbit: drag right rotates the scene right (camera orbits
                    // left), drag down rotates it down (camera moves up).
                    window.yaw = pressYaw - (mouse.x - pressX) * 0.25;
                    window.pitch = Math.max(-85, Math.min(85, pressPitch + (mouse.y - pressY) * 0.25));
                }
                onWheel: function(wheel) {
                    if (wheel.angleDelta.y !== 0) {
                        window.zoomBy(
                            Math.exp(-wheel.angleDelta.y / 900),
                            wheel.x / Math.max(1, viewMouse.width),
                            wheel.y / Math.max(1, viewMouse.height)
                        );
                    }
                }
                Keys.onPressed: function(event) {
                    // GeoGebra/Matplotlib-style navigation: arrows pan, +/- zoom, Home/R reset.
                    var panStep = 40.0;
                    if (event.key === Qt.Key_Left) { window.panView(-panStep, 0); event.accepted = true; }
                    else if (event.key === Qt.Key_Right) { window.panView(panStep, 0); event.accepted = true; }
                    else if (event.key === Qt.Key_Up) { window.panView(0, panStep); event.accepted = true; }
                    else if (event.key === Qt.Key_Down) { window.panView(0, -panStep); event.accepted = true; }
                    else if (event.key === Qt.Key_Plus || event.key === Qt.Key_Equal) { window.zoomBy(0.8); event.accepted = true; }
                    else if (event.key === Qt.Key_Minus || event.key === Qt.Key_Underscore) { window.zoomBy(1.25); event.accepted = true; }
                    else if (event.key === Qt.Key_Home || event.key === Qt.Key_R) { window.resetView(); event.accepted = true; }
                }
            }

            Item {
                id: axisLabelLayer
                objectName: "axisLabelLayer"
                anchors.fill: parent
                z: 4
                // Layout all labels in one pass: project along the same axis-normal
                // offset as before, clamp to the viewport, then keep axis names and
                // the origin ahead of tick labels and drop ticks that would overlap.
                property var resolvedLabels: {
                    window.yaw;
                    window.pitch;
                    window.distance;
                    window.targetX;
                    window.targetY;
                    window.targetZ;
                    width;
                    height;
                    view3d.camera;
                    view3d.width;
                    view3d.height;
                    explorer.labels;
                    explorer.tickFontSize;
                    explorer.fontPixelSize;
                    explorer.fontFamily;
                    explorer.fontWeight;
                    explorer.labelWeight;
                    explorer.range;
                    if (!view3d.camera || width <= 0 || height <= 0)
                        return [];
                    return layoutLabels();
                }
                function layoutLabels() {
                    var entries = explorer.labels || [];
                    var order = [];
                    for (var i = 0; i < entries.length; ++i) {
                        var m = entries[i];
                        var rank = m.kind === "axis" ? 0 : (m.kind === "origin" ? 1 : 2);
                        order.push({ item: m, rank: rank, index: i });
                    }
                    order.sort(function(a, b) {
                        return a.rank !== b.rank ? a.rank - b.rank : a.index - b.index;
                    });
                    var placed = [];
                    var result = [];
                    var axisEps = Math.max(1e-6, explorer.range * 0.04);
                    var margin = 2.0;
                    for (var k = 0; k < order.length; ++k) {
                        var label = order[k].item;
                        var p = view3d.mapFrom3DScene(
                            Qt.vector3d(label.sx, label.sy, label.sz));
                        if (!(p.z > 0) || p.x < -30 || p.x > width + 30
                            || p.y < -30 || p.y > height + 30)
                            continue;
                        var ax = label.axis === "x" ? 1 : 0;
                        var ay = label.axis === "y" ? -1 : 0;
                        var az = label.axis === "z" ? 1 : 0;
                        var pa = view3d.mapFrom3DScene(Qt.vector3d(
                            label.sx + ax * axisEps, label.sy + az * axisEps,
                            label.sz + ay * axisEps));
                        var dx = pa.x - p.x;
                        var dy = pa.y - p.y;
                        var len = Math.max(1e-6, Math.hypot(dx, dy));
                        var nx = -dy / len;
                        var ny = dx / len;
                        var offset = label.kind === "tick"
                            ? (label.axis === "x" ? -7.0 : 7.0) : 0.0;
                        var fontSize = (label.kind === "tick" || label.kind === "origin")
                            ? explorer.tickFontSize : explorer.fontPixelSize;
                        var weight = label.kind === "axis"
                            ? explorer.labelWeight : explorer.fontWeight;
                        var textW = Math.max(8.0, String(label.text).length * fontSize * 0.58 + 4.0);
                        var textH = fontSize * 1.15;
                        var cx = p.x + nx * offset;
                        var cy = p.y + ny * offset;
                        // Keep fully inside the viewport so edge labels stay readable.
                        cx = Math.max(textW / 2 + margin, Math.min(width - textW / 2 - margin, cx));
                        cy = Math.max(textH / 2 + margin, Math.min(height - textH / 2 - margin, cy));
                        var x0 = cx - textW / 2 - 1.0;
                        var x1 = cx + textW / 2 + 1.0;
                        var y0 = cy - textH / 2 - 1.0;
                        var y1 = cy + textH / 2 + 1.0;
                        var overlap = false;
                        for (var j = 0; j < placed.length; ++j) {
                            var r = placed[j];
                            if (x0 < r.x1 && x1 > r.x0 && y0 < r.y1 && y1 > r.y0) {
                                overlap = true;
                                break;
                            }
                        }
                        if (overlap && label.kind === "tick")
                            continue;
                        placed.push({ x0: x0, x1: x1, y0: y0, y1: y1 });
                        result.push({
                            text: label.text,
                            color: label.color,
                            kind: label.kind,
                            axis: label.axis,
                            screenX: cx,
                            screenY: cy,
                            fontSize: fontSize,
                            weight: weight
                        });
                    }
                    return result;
                }
                Repeater {
                    id: axisLabelRepeater
                    objectName: "axisLabelRepeater"
                    model: axisLabelLayer.resolvedLabels
                    delegate: Text {
                        objectName: "axisLabel"
                        required property var modelData
                        text: modelData.text
                        color: modelData.color
                        font.pixelSize: modelData.fontSize
                        font.family: explorer.fontFamily
                        font.weight: modelData.weight
                        x: Math.round(modelData.screenX - width / 2)
                        y: Math.round(modelData.screenY - height / 2)
                    }
                }
            }

            Rectangle {
                objectName: "meshOverlay"
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.margins: 12
                width: overlayText.implicitWidth + 16
                height: overlayText.implicitHeight + 8
                radius: 4
                color: "#14000000"
                border.width: 1
                border.color: explorer.gridColor
                Text {
                    id: overlayText
                    objectName: "meshOverlayText"
                    anchors.centerIn: parent
                    color: explorer.textColor
                    text: "adaptive CPU mesh → QQuick3DGeometry"
                    font.family: explorer.fontFamily
                    font.weight: explorer.fontWeight
                }
            }
        }

        TextArea {
            id: log
            readOnly: true
            wrapMode: TextEdit.Wrap
            text: "Event log:\n"
                  + "· drag over the view = orbit, wheel = zoom\n"
                  + "· surface mode: max px err = screen-space error vs the centre-fan triangles (smaller = finer)\n"
                  + "· surface mode: max depth = quadtree refinement limit (2^depth cells per axis at most)\n"
                  + "· implicit mode: F(x,y,z)=0 marching cubes; GGB rule ~40 px/cell, capped at max cells (25)\n"
                  + "· curve mode: t min/t max default to undefined (undefined = bounded ±2π auto range)\n"
                  + "· circle mode: analytic conic path with GGB longitude formula (~round at every zoom)\n"
                  + "· the surface is generated on the CPU and uploaded as a triangle mesh\n"
        }
    }

    footer: ToolBar {
        RowLayout {
            anchors.fill: parent
            Label { id: statusLabel; text: "ready" }
            Item { Layout.fillWidth: true }
            Label { text: "QtQuick3D · " + explorer.vertices + " verts" }
        }
    }
}
