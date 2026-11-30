"""Small read-only VisPy outlines in the embedded viewer's 3D scene."""
import numpy as np
from matplotlib.colors import to_rgba

from .sampling_geometry import COLORS


class SamplingScene:
    def __init__(self, window):
        self.window = window
        self.lines = None

    def update(self, geometry):
        viewer = self.window.embedding.viewer
        canvas = getattr(self.window.embedding.qt_viewer, "canvas", None)
        if geometry is None or canvas is None or viewer.dims.ndisplay != 3 or viewer.dims.ndim != 3:
            if self.lines is not None:
                self.lines.visible = False
            return
        from vispy.scene.visuals import Line
        if self.lines is None:
            self.lines = Line(parent=canvas.view.scene, connect="segments", width=2)
            self.lines.interactive = False
            self.lines.order = 100
            self.lines.set_gl_state(depth_test=False)
        state = self.window.project_state
        _, _, height, width = state.working_dataset.standardized_shape
        _, dy, dx = state.voxel_spacing_zyx_um
        oy, ox = state.working_offset_yx
        y0, y1 = (oy - .5) * dy, (oy + height - .5) * dy
        x0, x1 = (ox - .5) * dx, (ox + width - .5) * dx
        corners = np.array([(y0, x0), (y0, x1), (y1, x1), (y1, x0)])
        points, colors = [], []

        def edge(start, end, key):
            points.extend((start, end))
            colors.extend([to_rgba(COLORS[key])] * 2)

        planes = [(geometry.first * geometry.spacing, "first"), (geometry.last * geometry.spacing, "last")]
        planes.extend((z, "effective") for bounds in geometry.spans(geometry.effective) for z in bounds)
        for z, key in planes:
            for start, end in zip(corners, np.roll(corners, -1, axis=0)):
                count = {"first": 1, "last": 8, "effective": 16}[key]
                for part in range(count):
                    a = start + (end - start) * (part / count)
                    b = start + (end - start) * ((part + (1 if count == 1 else .6)) / count)
                    edge((z, *a), (z, *b), key)
        for z0, z1 in geometry.spans(geometry.tissue & ~geometry.effective):
            for y, x in corners:
                edge((z0, y, x), (z1, y, x), "guard")
        order = viewer.dims.displayed[::-1]
        self.lines.set_data(pos=np.asarray(points, dtype=np.float32)[:, order], color=np.asarray(colors))
        self.lines.visible = True

    def close(self):
        if self.lines is not None:
            self.lines.parent = None
            self.lines = None
