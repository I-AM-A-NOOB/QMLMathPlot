// Explorer host shell: expression controls, presets, log and stats. The 3-D scene is the
// reusable Plot3DView bound to explorer.plot (MVVM); the host QML owns no camera state.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QmlMathPlot3D 1.0

ApplicationWindow {
    id: window
    width: 1280
    height: 800
    visible: true
    title: "QMLMathPlot3D — adaptive surface explorer"
    color: explorer.plot.background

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

    function boundText(value) {
        // QVariant None arrives in QML as undefined (not null).
        return (value === null || value === undefined) ? "" : String(value);
    }

    function updateStatus() {
        statusLabel.text = "vertices " + explorer.vertices
                + " · triangles " + explorer.triangles
                + " · build " + explorer.buildMs.toFixed(1) + " ms"
                + " · range ±" + explorer.plot.camera.range.toFixed(2)
                + "  (left drag orbit · shift/right drag pan · wheel/+- zoom"
                + " · arrows orbit · shift+arrows pan · Home/R reset)";
    }

    function draw() {
        if (explorer.mode === "curve")
            explorer.drawInput(expressionField.text, tMinField.text, tMaxField.text);
        else if (explorer.mode === "parametric")
            explorer.drawParametricInput(expressionField.text, uMinField.text, uMaxField.text,
                                         vMinField.text, vMaxField.text);
        else
            explorer.setExpression(expressionField.text);
        window.updateStatus();
    }

    Component.onCompleted: {
        modeBox.currentIndex = 0;
        expressionField.text = explorer.expression;
        toleranceSlider.value = explorer.tolerance;
        depthSpin.value = explorer.maxDepth;
        resolutionSpin.value = explorer.resolution;
        window.updateStatus();
    }

    Connections {
        target: explorer
        function onStatsChanged() { window.updateStatus(); }
    }

    header: ToolBar {
        RowLayout {
            anchors.fill: parent
            Label { text: "theme" }
            ComboBox {
                id: themeBox
                objectName: "themeBox"
                model: explorer.plot.available_themes
                currentIndex: Math.max(0, explorer.plot.available_themes.indexOf(explorer.plot.theme))
                Layout.preferredWidth: 150
                onActivated: {
                    explorer.plot.theme = currentText;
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
                checked: explorer.sceneObject.wireframeVisible
                onToggled: explorer.sceneObject.wireframeVisible = checked
            }
            Button {
                text: "Reset view"
                onClicked: explorer.plot.camera.reset()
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

            Plot3DView {
                id: plotView
                objectName: "plotView"
                anchors.fill: parent
                plot: explorer.plot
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
                border.color: explorer.plot.grid_color
                Text {
                    id: overlayText
                    objectName: "meshOverlayText"
                    anchors.centerIn: parent
                    color: explorer.plot.text_color
                    text: "adaptive CPU mesh → QQuick3DGeometry"
                    font.family: explorer.plot.font_family
                    font.weight: explorer.plot.font_weight
                }
            }
        }

        TextArea {
            id: log
            readOnly: true
            wrapMode: TextEdit.Wrap
            text: "Event log:\n"
                  + "· drag over the view = orbit, wheel = zoom at cursor\n"
                  + "· keyboard: arrows orbit, shift+arrows pan, =/- zoom, Home/R reset\n"
                  + "· surface mode: max px err = screen-space error vs the centre-fan triangles\n"
                  + "· surface mode: max depth = quadtree refinement limit\n"
                  + "· implicit mode: F(x,y,z)=0 marching cubes / analytic quadrics\n"
                  + "· curve mode: t min/t max default to undefined (bounded ±2π auto)\n"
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
