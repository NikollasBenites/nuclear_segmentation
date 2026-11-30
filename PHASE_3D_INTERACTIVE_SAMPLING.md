# Interactive sampling in NuCytoSeg

Development started at `3d7e646` on `feature/nucytoseg-qt6-shell`. The native scientific reference is `0a5aa3d`.

## Counting controls

Each tissue slider and its integer editor share the same optical-plane range. Either boundary may meet the other. Editing one never moves the other. The guard retains its micrometre editor and a 1000-interval drag scale. Labels and values share the upper row, leaving the full row below for the slider. A native combo exposes the four guard modes in narrow panels. Follow boundary position is opt-in and changes only the viewer's Z coordinate.

The initial control gate passed all 43 tests in the slider, quantification and mask review groups on Linux.

## Orthogonal workspace

Mask Review → ROI & Counting opens Orthogonal Views in Results / Preview. The same tab is available in Preprocessing. Select working fluorescence, a calculated Z correction or a compatible prepared channel. Coordinate editors use acquisition indices including the crop offset. Click a section to navigate, then use the View menu to assign its Z. The menu also enables XY alongside XZ and YZ. Detach and Redock move the existing widget, preserving its selection and crosshair. Initial sampling uses the session's existing segmentation configuration. Measurement runs continue through the original filtering controller.

The workspace, results and processing-preset group passed 12 Linux tests.

## Sampling geometry

Both inspectors use the authoritative `density_z_planes` function. Solid orange and dashed violet mark optical-plane centres. Amber spans cover the complete excluded voxels. Dotted teal lines mark the outer effective voxel edges. The strict guard comparison excludes an active surface even at zero guard depth. The interactive view draws these artists above section-sized mask overlays. Excluded objects use a striped fill and the crosshair readout names their classification. Eligibility is withheld while pending controls differ from the measured settings.

The optional 3D overview shows the bounding planes, guard slabs and a labelled subsample of the reviewed ROI. The optional main-viewer display adds a 2D status readout or noninteractive VisPy line segments in 3D. The line visual is outside the napari layer list and scientific export path.

## Z profiles

All four correction diagnostics retain their original curves and share physical Z annotations. A checkbox hides the guard and effective overlays. The QC graph labels each boundary separately, reuses the cached percentile series, and retains compatible pan/zoom when just the sampling settings change. The correction, gain and source channel stay under their existing controllers.
