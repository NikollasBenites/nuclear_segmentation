# NuCytoSeg Phase 3 integration

## 3A.4 panel restoration

The three arrow buttons below the embedded viewer remain accessible when peripheral panels are hidden, including through a preset or Focus Mode. Qt supplies directional rendering, keyboard focus and Space activation. The left panel also retains its own collapsed rail. Expansion reuses the panel widgets and their models. Optional expanded widths extend the existing workspace/v1 settings. Results height accounts for the splitter handle.

Linux Xorg passed 62 workspace, scientific and rendered appearance tests. Mouse clicks closed and reopened every panel at 1024 × 680 in Dark and 1440 × 900 in Light. At 150% scale the interaction and embedded-canvas appearance tests passed again.

## 3B.1 orthogonal counting volume

Open **Quantification → Inspect counting volume** after accepting the nuclear ROI. Click any section or change an acquisition voxel coordinate. Physical axes incorporate anisotropy and the XY crop origin. Original working fluorescence, actual edited labels, retained masks and effective planes supply the three sections. The optional calibrated 3D point overview samples at most 36 positions per axis and can miss thin structures. Read full-resolution boundaries in the orthogonal planes. Edit tissue and guards in the existing ROI & Counting controls.

Segmentation detects objects. Morphology, channel filters, manual decisions and the established guard and counting-point tests determine eligibility. First/last guards use minimum/maximum object Z with XY centroid at the entry plane. Both/none use centroid sampling. The effective denominator sums reviewed ROI voxel counts on eligible planes times voxel volume. This descriptive retained-object density depends on segmentation and sampling design. Sterio's disector uses paired sections and a defined sampling design. Orthogonal rendering alone provides no unbiasedness guarantee. [Sterio (1984)](https://doi.org/10.1111/j.1365-2818.1984.tb02501.x)

The 38 existing quantification and boundary cases passed. The new anisotropic, offset, irregular-ROI and unilateral-guard test identified a missing fallback for legacy sessions without an explicit source channel. The corrected inspector passed its coordinate, inclusion, volume, 3D and invalidation checks.
