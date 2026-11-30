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

## Typography and slider audit

The desktop launcher established an 11 pt minimum, while the theme forced 13 pt body text and the narrow parameter panel overrode it to 11 pt. Body text now uses the platform preference with an 11 pt floor throughout the shell. Resizing changes the margins and layout. Panel headings, branding and the welcome title retain their hierarchy. Plot titles use the body size and axis, tick and legend labels are one point smaller with a 10 pt floor. Both appearance profiles use the same roles.

The volume, sphericity, channel intensity and perinuclear thresholds use the full-width slider layout. Both normalization percentile workflows retain 0–100 exact three-decimal editors and add sliders. Layer opacity and protected brush size already have sliders with numerical editors. The review also covered exact association cutoffs and Z-correction gain/smoothing settings. These remain numerical editors because changing them configures a later execution. Stored guard depths above the ordinary six decimal places expand the editor precision when reopened.

The filtering, desktop-shell, appearance, preset and orthogonal group passed 48 tests. Separate tests check the rendered point sizes at two widths, mouse-track and typed plane selection, explicit pending settings across sessions and disk reopen, and suppression of scientific filtering during dragging.
