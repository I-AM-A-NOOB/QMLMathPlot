// Qt Quick 3D explorer: a small interactive surface workbench.
// Toolbar: expression, presets, tolerance/depth, reset view.
// View: drag to orbit, wheel to zoom. The 3D scene uses the adaptive CPU mesh uploaded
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
    readonly property var curveSamples: [
        "cos(t), sin(t), t / 3",
        "cos(t), sin(t), 0.3*t",
        "sin(3*t), cos(3*t), t / 4",
        "cos(t), sin(2*t), sin(3*t)"
    ]
    readonly property var circleSamples: ["1", "2", "3"]
    readonly property var hyperbolaSamples: ["1, 1", "2, 1", "1, 2"]
    readonly property var parabolaSamples: ["1", "2", "0.5"]
    readonly property var activeSamples:
        explorer.mode === "implicit" ? implicitSamples
        : explorer.mode === "curve" ? curveSamples
        : explorer.mode === "circle" ? circleSamples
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

    // Wheel zoom is unbounded apart from a numeric guard against 0/overflow.  Deep
    // zooms intentionally become undersampled rather than blocking the camera.
    function zoomBy(factor) {
        var next = targetDistance * factor;
        if (!isFinite(next) || next <= 0)
            return;
        targetDistance = Math.max(1e-6, Math.min(1e6, next));
    }
    function stopZoom() {
        targetDistance = window.distance;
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
        targetX += -dx * wpp * r[0] + dy * wpp * u[0];
        targetY += -dx * wpp * r[1] + dy * wpp * u[1];
        targetZ += -dx * wpp * r[2] + dy * wpp * u[2];
        cameraMoved();
    }
    // Arrow keys move the view (camera target) in the pressed screen direction.
    function panView(dx, dy) {
        var wpp = worldPerPixel();
        var r = cameraRight();
        var u = cameraUp();
        targetX += dx * wpp * r[0] + dy * wpp * u[0];
        targetY += dx * wpp * r[1] + dy * wpp * u[1];
        targetZ += dx * wpp * r[2] + dy * wpp * u[2];
        cameraMoved();
    }
    function resetView() {
        window.stopZoom();
        window.targetX = 0; window.targetY = 0; window.targetZ = 0;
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
        // optional in this demo (undefined = bounded auto range).
        explorer.drawInput(expressionField.text, tMinField.text, tMaxField.text);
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
        interval: 180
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
        onTriggered: {
            const delta = window.targetDistance - window.distance;
            if (Math.abs(delta) < 0.002)
                window.distance = window.targetDistance;
            else
                window.distance += delta * 0.28;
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
                    { text: "curve (t -> x,y,z)", value: "curve" },
                    { text: "circle (analytic)", value: "circle" },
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
                    : explorer.mode === "circle" ? "r ="
                    : explorer.mode === "hyperbola" ? "a, b ="
                    : explorer.mode === "parabola" ? "p ="
                    : explorer.mode === "curve" ? "curve =" : "z =" }
            TextField {
                id: expressionField
                objectName: "expressionField"
                Layout.fillWidth: true
                placeholderText: explorer.mode === "implicit"
                    ? "x,y,z expression: x*x + y*y + z*z - 1 …"
                    : explorer.mode === "curve"
                    ? "x(t), y(t), z(t): cos(t), sin(t), t / 3 …"
                    : explorer.mode === "circle"
                    ? "radius: 2"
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
            Button { text: "Draw"; onClicked: window.draw() }
            ComboBox {
                id: sampleBox
                model: window.activeSamples
                onActivated: {
                    expressionField.text = window.activeSamples[currentIndex];
                    window.draw();
                }
            }
            Label { text: "max px err"; visible: explorer.mode === "surface" }
            Slider {
                id: toleranceSlider
                objectName: "toleranceSlider"
                visible: explorer.mode === "surface"
                Layout.preferredWidth: 120
                from: 0.5; to: 5.0; stepSize: 0.1; value: explorer.tolerance
                onMoved: {
                    explorer.tolerance = value;
                    explorer.rebuild();
                    window.updateStatus();
                }
            }
            Label { text: "max depth"; visible: explorer.mode === "surface" }
            SpinBox {
                id: depthSpin
                objectName: "depthSpin"
                visible: explorer.mode === "surface"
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
                        roughness: 1.0
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }

                Model {
                    geometry: backendAxisXTicksGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.tickColor
                        roughness: 0.8
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }
                Model {
                    geometry: backendAxisYTicksGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.tickColor
                        roughness: 0.8
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }
                Model {
                    geometry: backendAxisZTicksGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.tickColor
                        roughness: 0.8
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }
                Model {
                    geometry: backendAxisXGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.axisColor
                        roughness: 0.8
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }
                Model {
                    geometry: backendAxisYGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.axisColor
                        roughness: 0.8
                        metalness: 0.0
                        cullMode: Material.NoCulling
                    }
                }
                Model {
                    geometry: backendAxisZGeometry
                    materials: PrincipledMaterial {
                        baseColor: explorer.axisColor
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
                    if (wheel.angleDelta.y !== 0)
                        window.zoomBy(Math.exp(-wheel.angleDelta.y / 900));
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
                anchors.fill: parent
                z: 4
                Repeater {
                    model: explorer.labels
                    delegate: Text {
                        objectName: "axisLabel"
                        required property var modelData
                        text: modelData.text
                        color: modelData.color
                        font.pixelSize: modelData.kind === "tick" || modelData.kind === "origin"
                            ? explorer.tickFontSize : explorer.fontPixelSize
                        readonly property real axisEps: Math.max(1e-6, explorer.range * 0.04)
                        property var axisVector: modelData.axis === "x" ? Qt.vector3d(1, 0, 0)
                                               : modelData.axis === "y" ? Qt.vector3d(0, 0, -1)
                                               : modelData.axis === "z" ? Qt.vector3d(0, 1, 0)
                                               : Qt.vector3d(0, 0, 0)
                        property var p: {
                            // Read the camera state so this binding refreshes on orbit/zoom.
                            window.yaw;
                            window.pitch;
                            window.distance;
                            window.targetX;
                            window.targetY;
                            window.targetZ;
                            return view3d.mapFrom3DScene(
                                Qt.vector3d(modelData.sx, modelData.sy, modelData.sz));
                        }
                        property var pAxis: view3d.mapFrom3DScene(Qt.vector3d(
                            modelData.sx + axisVector.x * axisEps,
                            modelData.sy + axisVector.y * axisEps,
                            modelData.sz + axisVector.z * axisEps))
                        property real axisDx: pAxis.x - p.x
                        property real axisDy: pAxis.y - p.y
                        property real axisLen: Math.max(1e-6, Math.hypot(axisDx, axisDy))
                        // GGB DrawAxis3D.updateDecorations: offset numbers along the
                        // screen-space normal of the projected axis.
                        property real normalX: -axisDy / axisLen
                        property real normalY: axisDx / axisLen
                        property real labelOffset: modelData.kind === "tick"
                            ? (modelData.axis === "x" ? -7.0 : 7.0) : 0.0
                        x: Math.round(p.x - width / 2 + normalX * labelOffset)
                        y: Math.round(p.y - height / 2 + normalY * labelOffset)
                        visible: p.z > 0 && p.x > -30 && p.x < parent.width + 30
                                 && p.y > -30 && p.y < parent.height + 30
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
