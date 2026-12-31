// Reusable 3-D view. Hosts create and own a Plot3D model and inject it:
//     Plot3DView { plot: myPlot; anchors.fill: parent }
// The view binds model state to QtQuick3D nodes and delegates all camera interaction to
// Camera3D; it does not parse expressions or own transient camera state.
import QtQuick
import QtQuick3D
import QmlMathPlot3D 1.0

Item {
    id: root
    objectName: "plot3DView"
    implicitWidth: 900
    implicitHeight: 700
    clip: true
    focus: true
    activeFocusOnTab: true

    // Unlike OS key auto-repeat (which starts after a short delay and then repeats in
    // bursts), the held-key timer integrates by elapsed time so a tap has one eased step
    // and holding a key moves continuously.
    property var _heldKeys: ({})
    property var _keyCommands: ({})
    property real _lastTickMs: 0
    property real _keyOrbitStep: 10.0
    property real _keyPanStep: 0.1
    property real _keyZoomStep: 0.9
    property int _keyRepeatInterval: 100

    Keys.onPressed: function(event) {
        var command = root._commandFor(event);
        if (command === "")
            return;
        event.accepted = true;
        if (event.isAutoRepeat)
            return;
        if (command === "reset") {
            root._clearHeldKeys();
            root._camera().reset();
            return;
        }
        root._keyCommands[event.key] = command;
        root._heldKeys[command] = (root._heldKeys[command] || 0) + 1;
        root._ensureKeyTimer();
        root._keyStep(command, 1.0);
    }
    Keys.onReleased: function(event) {
        var command = root._keyCommands[event.key];
        if (command === undefined)
            return;
        event.accepted = true;
        if (event.isAutoRepeat)
            return;
        delete root._keyCommands[event.key];
        var count = (root._heldKeys[command] || 0) - 1;
        if (count > 0)
            root._heldKeys[command] = count;
        else
            delete root._heldKeys[command];
        if (Object.keys(root._keyCommands).length === 0)
            keyTimer.stop();
    }
    onActiveFocusChanged: {
        if (!activeFocus)
            root._clearHeldKeys();
    }

    Timer {
        id: keyTimer
        interval: 16
        repeat: true
        onTriggered: root._keyTick()
    }

    function _commandFor(event) {
        var shift = (event.modifiers & Qt.ShiftModifier) !== 0;
        if (event.key === Qt.Key_Left)
            return shift ? "panLeft" : "rotateLeft";
        if (event.key === Qt.Key_Right)
            return shift ? "panRight" : "rotateRight";
        if (event.key === Qt.Key_Up)
            return shift ? "panUp" : "rotateUp";
        if (event.key === Qt.Key_Down)
            return shift ? "panDown" : "rotateDown";
        if (event.key === Qt.Key_Plus || event.key === Qt.Key_Equal)
            return "zoomIn";
        if (event.key === Qt.Key_Minus || event.key === Qt.Key_Underscore)
            return "zoomOut";
        if (event.key === Qt.Key_Home || event.key === Qt.Key_R)
            return "reset";
        return "";
    }

    function _clearHeldKeys() {
        root._heldKeys = ({});
        root._keyCommands = ({});
        keyTimer.stop();
    }

    function _ensureKeyTimer() {
        if (!keyTimer.running) {
            root._lastTickMs = Date.now();
            keyTimer.start();
        }
    }

    function _keyStep(command, fraction) {
        var camera = root._camera();
        if (command === "rotateLeft")
            camera.animate_orbit(-root._keyOrbitStep * fraction, 0);
        else if (command === "rotateRight")
            camera.animate_orbit(root._keyOrbitStep * fraction, 0);
        else if (command === "rotateUp")
            camera.animate_orbit(0, root._keyOrbitStep * fraction);
        else if (command === "rotateDown")
            camera.animate_orbit(0, -root._keyOrbitStep * fraction);
        else if (command === "panLeft")
            camera.animate_pan_pixels(-root._keyPanStep * root.width * fraction, 0);
        else if (command === "panRight")
            camera.animate_pan_pixels(root._keyPanStep * root.width * fraction, 0);
        else if (command === "panUp")
            camera.animate_pan_pixels(0, -root._keyPanStep * root.height * fraction);
        else if (command === "panDown")
            camera.animate_pan_pixels(0, root._keyPanStep * root.height * fraction);
        else if (command === "zoomIn")
            camera.zoom_by(Math.pow(root._keyZoomStep, fraction), 0.5, 0.5);
        else if (command === "zoomOut")
            camera.zoom_by(Math.pow(root._keyZoomStep, -fraction), 0.5, 0.5);
    }

    function _keyTick() {
        if (Object.keys(root._keyCommands).length === 0) {
            keyTimer.stop();
            return;
        }
        var now = Date.now();
        var dt = Math.min(100, Math.max(0, now - root._lastTickMs));
        root._lastTickMs = now;
        if (dt <= 0)
            return;
        var camera = root._camera();
        var fraction = dt / root._keyRepeatInterval;

        var yaw = 0;
        var pitch = 0;
        if (root._heldKeys.rotateLeft)
            yaw -= 1;
        if (root._heldKeys.rotateRight)
            yaw += 1;
        if (root._heldKeys.rotateUp)
            pitch += 1;
        if (root._heldKeys.rotateDown)
            pitch -= 1;
        if (yaw !== 0 && pitch !== 0) {
            yaw *= Math.SQRT1_2;
            pitch *= Math.SQRT1_2;
        }
        if (yaw !== 0 || pitch !== 0) {
            camera.animate_orbit(yaw * root._keyOrbitStep * fraction,
                                 pitch * root._keyOrbitStep * fraction);
        }

        var dx = 0;
        var dy = 0;
        if (root._heldKeys.panLeft)
            dx -= 1;
        if (root._heldKeys.panRight)
            dx += 1;
        if (root._heldKeys.panUp)
            dy -= 1;
        if (root._heldKeys.panDown)
            dy += 1;
        if (dx !== 0 && dy !== 0) {
            dx *= Math.SQRT1_2;
            dy *= Math.SQRT1_2;
        }
        if (dx !== 0 || dy !== 0) {
            camera.animate_pan_pixels(dx * root._keyPanStep * root.width * fraction,
                                      dy * root._keyPanStep * root.height * fraction);
        }

        var zoom = 0;
        if (root._heldKeys.zoomIn)
            zoom += 1;
        if (root._heldKeys.zoomOut)
            zoom -= 1;
        if (zoom !== 0)
            camera.zoom_by(Math.pow(root._keyZoomStep, zoom * fraction), 0.5, 0.5);
    }

    property Plot3D plot: defaultPlot
    property QtObject camera: root.plot.camera

    function _camera() {
        return root.plot.camera;
    }

    function _syncViewport() {
        root._camera().set_viewport(width, height);
    }
    Component.onCompleted: root._syncViewport()
    onWidthChanged: root._syncViewport()
    onHeightChanged: root._syncViewport()

    View3D {
        id: view3d
        objectName: "view3d"
        anchors.fill: parent
        camera: perspectiveCamera

        environment: SceneEnvironment {
            clearColor: root.plot.background
            backgroundMode: SceneEnvironment.Color
            antialiasingMode: SceneEnvironment.MSAA
            antialiasingQuality: SceneEnvironment.High
        }

        PerspectiveCamera {
            id: perspectiveCamera
            position: root._camera().scene_eye
            eulerRotation: root._camera().euler_rotation
            clipNear: root._camera().clip_near
            clipFar: root._camera().clip_far
            fieldOfView: root._camera().fov

            DirectionalLight {
                brightness: 0.75
            }
        }

        DirectionalLight {
            rotation: Qt.quaternion(0.88111955, -0.27781591, 0.36497170, 0.11507513)
            brightness: 0.55
        }

        Model {
            geometry: renderer.gridGeometry
            visible: root.plot.grid
            materials: PrincipledMaterial {
                baseColor: root.plot.grid_color
                opacity: root.plot.grid_alpha
                lighting: PrincipledMaterial.NoLighting
                roughness: 1.0
                metalness: 0.0
                cullMode: Material.NoCulling
            }
        }
        Model {
            geometry: renderer.tickXGeometry
            materials: PrincipledMaterial {
                baseColor: root.plot.tick_color
                lighting: PrincipledMaterial.NoLighting
                roughness: 0.8
                metalness: 0.0
                cullMode: Material.NoCulling
            }
        }
        Model {
            geometry: renderer.tickYGeometry
            materials: PrincipledMaterial {
                baseColor: root.plot.tick_color
                lighting: PrincipledMaterial.NoLighting
                roughness: 0.8
                metalness: 0.0
                cullMode: Material.NoCulling
            }
        }
        Model {
            geometry: renderer.tickZGeometry
            materials: PrincipledMaterial {
                baseColor: root.plot.tick_color
                lighting: PrincipledMaterial.NoLighting
                roughness: 0.8
                metalness: 0.0
                cullMode: Material.NoCulling
            }
        }
        Model {
            geometry: renderer.axisXGeometry
            materials: PrincipledMaterial {
                baseColor: root.plot.axis_color
                lighting: PrincipledMaterial.NoLighting
                roughness: 0.8
                metalness: 0.0
                cullMode: Material.NoCulling
            }
        }
        Model {
            geometry: renderer.axisYGeometry
            materials: PrincipledMaterial {
                baseColor: root.plot.axis_color
                lighting: PrincipledMaterial.NoLighting
                roughness: 0.8
                metalness: 0.0
                cullMode: Material.NoCulling
            }
        }
        Model {
            geometry: renderer.axisZGeometry
            materials: PrincipledMaterial {
                baseColor: root.plot.axis_color
                lighting: PrincipledMaterial.NoLighting
                roughness: 0.8
                metalness: 0.0
                cullMode: Material.NoCulling
            }
        }

        Repeater3D {
            model: renderer.renderObjects
            delegate: Model {
                objectName: "surfaceObject"
                geometry: model.geometry
                visible: model.sceneObject.visible
                materials: PrincipledMaterial {
                    baseColor: model.sceneObject.color
                    roughness: 0.6
                }
            }
        }

        Repeater3D {
            model: renderer.renderObjects
            delegate: Model {
                objectName: "wireframeObject"
                geometry: model.wireGeometry
                visible: model.sceneObject.visible && model.sceneObject.wireframeVisible
                materials: CustomMaterial {
                    shadingMode: CustomMaterial.Unshaded
                    property color tint: root.plot.wire_color
                    property real alpha: model.sceneObject.wireframeOpacity
                    property real depthBias: 0.0000001
                    vertexShader: "wire.vert"
                    fragmentShader: "wire.frag"
                    sourceBlend: CustomMaterial.SrcAlpha
                    destinationBlend: CustomMaterial.OneMinusSrcAlpha
                }
            }
        }
    }

    MouseArea {
        id: viewMouse
        objectName: "viewMouse"
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        preventStealing: true
        focus: false
        hoverEnabled: false
        property real lastX: 0
        property real lastY: 0
        property bool panning: false

        onPressed: function(mouse) {
            root.forceActiveFocus();
            root._clearHeldKeys();
            root._camera().stop_animation();
            lastX = mouse.x;
            lastY = mouse.y;
            panning = mouse.button === Qt.RightButton
                      || (mouse.modifiers & Qt.ShiftModifier) !== 0;
        }
        onPositionChanged: function(mouse) {
            if (!pressed)
                return;
            var dx = mouse.x - lastX;
            var dy = mouse.y - lastY;
            lastX = mouse.x;
            lastY = mouse.y;
            if (panning)
                root._camera().pan_pixels(dx, dy);
            else
                root._camera().orbit_by(dx, dy);
        }
        onWheel: function(wheel) {
            root.forceActiveFocus();
            var delta = wheel.angleDelta.y !== 0 ? wheel.angleDelta.y : wheel.pixelDelta.y;
            if (delta !== 0) {
                root._camera().zoom_wheel(
                    delta,
                    wheel.x / Math.max(1, width),
                    wheel.y / Math.max(1, height)
                );
                wheel.accepted = true;
            }
        }
    }

    Item {
        id: axisLabelLayer
        objectName: "axisLabelLayer"
        anchors.fill: parent
        z: 4
        property var resolvedLabels: {
            root.plot.camera.yaw;
            root.plot.camera.pitch;
            root.plot.camera.distance;
            root.plot.camera.scene_target;
            width;
            height;
            view3d.camera;
            view3d.width;
            view3d.height;
            renderer.labels;
            root.plot.tick_font_size;
            root.plot.font_size;
            root.plot.font_family;
            root.plot.font_weight;
            root.plot.label_weight;
            root.plot.camera.range;
            if (!view3d.camera || width <= 0 || height <= 0)
                return [];
            return layoutLabels();
        }

        function layoutLabels() {
            var entries = renderer.labels || [];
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
            var axisEps = Math.max(1e-6, root.plot.camera.range * 0.04);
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
                    ? root.plot.tick_font_size : root.plot.font_size;
                var weight = label.kind === "axis"
                    ? root.plot.label_weight : root.plot.font_weight;
                var textW = Math.max(8.0,
                    String(label.text).length * fontSize * 0.58 + 4.0);
                var textH = fontSize * 1.15;
                var cx = p.x + nx * offset;
                var cy = p.y + ny * offset;
                cx = Math.max(textW / 2 + margin,
                    Math.min(width - textW / 2 - margin, cx));
                cy = Math.max(textH / 2 + margin,
                    Math.min(height - textH / 2 - margin, cy));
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
                font.family: root.plot.font_family
                font.weight: modelData.weight
                x: Math.round(modelData.screenX - width / 2)
                y: Math.round(modelData.screenY - height / 2)
            }
        }
    }

    SceneRenderer {
        id: renderer
        objectName: "sceneRenderer"
        plot: root.plot
    }

    Plot3D {
        id: defaultPlot
    }
}
