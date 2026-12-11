function visibleMeshBounds(internal, index) {
    const vertices = internal.getDrawableVertices(index);
    const matrix = internal.localTransform;
    let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
    for (let i = 0; i < vertices.length; i += 2) {
        const x = vertices[i] * matrix.a + vertices[i + 1] * matrix.c + matrix.tx;
        const y = vertices[i] * matrix.b + vertices[i + 1] * matrix.d + matrix.ty;
        left = Math.min(left, x); right = Math.max(right, x);
        top = Math.min(top, y); bottom = Math.max(bottom, y);
    }
    return { left, right, top, bottom, x: (left + right) / 2, y: (top + bottom) / 2 };
}

function meshesMovedBy(internal, pattern) {
    const core = internal.coreModel;
    const rig = core._model;
    const parameters = rig.parameters;
    const choices = Array.from(core.getDrawableIds());
    const snapshot = parameters.values.slice();
    const indices = Array.from(parameters.ids).flatMap(
        (id, index) => pattern.test(id) ? [index] : []
    );
    if (!indices.length) return [];
    try {
        parameters.values.set(parameters.defaultValues);
        for (const index of indices) parameters.values[index] = parameters.minimumValues[index];
        core.update();
        const initial = rig.drawables.vertexPositions.map(vertices => vertices.slice());
        const initialOpacity = rig.drawables.opacities.slice();
        for (const index of indices) parameters.values[index] = parameters.maximumValues[index];
        core.update();
        return choices.flatMap((id, index) => {
            if (/bone/i.test(id) || Math.max(initialOpacity[index], rig.drawables.opacities[index]) < 0.1) return [];
            const moved = rig.drawables.vertexPositions[index].some(
                (value, vertex) => Math.abs(value - initial[index][vertex]) > 0.003
            );
            if (!moved) return [];
            return [{ id, ...visibleMeshBounds(internal, index) }];
        });
    } finally {
        parameters.values.set(snapshot);
        core.update();
    }
}



function median(values) {
    const sorted = [...values].sort((a, b) => a - b);
    const middle = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

function torsoAxis(internal, faceX, eyesY, faceUnit) {
    const drawables = internal.coreModel._model.drawables;
    const ids = Array.from(internal.coreModel.getDrawableIds());
    const chest = ids.flatMap((id, index) => {
        if (/bone/i.test(id) || drawables.opacities[index] < 0.15) return [];
        const mesh = visibleMeshBounds(internal, index);
        const width = mesh.right - mesh.left;
        // Wide accessories and effects are poor clues for the torso axis.
        if (width < faceUnit * 0.9 || width > faceUnit * 5.5 ||
            Math.abs(mesh.x - faceX) > faceUnit) return [];
        return [mesh];
    });
    const centers = [3, 3.8, 4.6].flatMap(distance => {
        const y = eyesY + faceUnit * distance;
        const slices = chest.filter(mesh => mesh.top <= y && mesh.bottom >= y);
        return slices.length ? [median(slices.map(mesh => mesh.x))] : [];
    });
    if (!centers.length) return faceX;
    const maxOffset = faceUnit * 0.5;
    return faceX + Math.max(-maxOffset, Math.min(maxOffset, median(centers) - faceX));
}

function portraitAnchors(model) {
    const internal = model.internalModel;
    const small = mesh =>
        mesh.right - mesh.left < internal.width * 0.12 &&
        mesh.bottom - mesh.top < internal.height * 0.09;
    const eyes = meshesMovedBy(internal, /^ParamEye[LR]?Open/i).filter(small);
    const mouth = meshesMovedBy(internal, /^ParamMouthOpen(?:Y|\d|$)/i).filter(small);
    if (eyes.length < 2 || !mouth.length) return null;

    const eyesY = median(eyes.map(mesh => mesh.y));
    const mouthY = median(mouth.map(mesh => mesh.y));
    const faceUnit = mouthY - eyesY;
    const faceX = median(mouth.map(mesh => mesh.x));
    const eyeX = (Math.min(...eyes.map(mesh => mesh.x)) +
                  Math.max(...eyes.map(mesh => mesh.x))) / 2;
    if (faceUnit < internal.height * 0.012 || faceUnit > internal.height * 0.065 ||
        Math.abs(faceX - eyeX) > faceUnit * 1.1) return null;

    return { x: torsoAxis(internal, faceX, eyesY, faceUnit), eyesY, faceUnit };
}
