# TIFF metadata resolution

Open a TIFF or OME-TIFF from **New Project**. For a file with multiple independent acquisitions, choose a series in the **Image Series Browser**. SubIFD pyramid levels and pages flagged as reduced-resolution images stay out of the series list. NuCytoSeg imports the full-resolution series and standardizes it to CZYX while preserving its pixel values and data type. For a known time axis, automatic import uses time index 0. The resolution dialog offers a time index when the axes require review or the dialog opens for calibration.

A TIFF with valid, unambiguous Z/Y/X spacing and axes opens automatically. **Resolve TIFF Metadata** opens when any required spacing or axis interpretation needs review. Each axis keeps its own detected spacing. Enter any missing spacing in µm, choose a candidate for a conflict, or type a measured replacement. For an unknown axis such as Q, enter the complete axis order using C for channel, Z for depth, and T for time. **Reset to Detected Values** clears your decisions. **Continue Import** becomes available when all three spacings and the axes are valid. **Cancel** preserves the active project. A single-plane image still requires Z spacing for the application's existing three-dimensional voxel model.

The dialog reports voxel volume as Z × Y × X and anisotropy as Z divided by the arithmetic mean of Y and X. Physical extent uses the full voxel footprint, so an axis with N voxels and step d has extent N × d. The advanced section and **Copy Metadata Report** include detected values and decisions. After import, open **Project → Image Provenance → View TIFF Metadata Report** to review the acquisition values, warnings, and current working calibration. Use **Apply Manual Calibration** in the existing calibration section for subsequent corrections. The project asks for confirmation when the change affects existing scientific results.

## Sources and validation

NuCytoSeg reads metadata from the selected TIFF series without decoding its pixel volume during inspection. Compatible positive, finite values are ranked in the order below.

1. NuCytoSeg exact TIFF v1.
2. OME-XML `PhysicalSizeX`, `PhysicalSizeY`, and `PhysicalSizeZ`.
3. Regular OME-XML `Plane PositionZ` intervals.
4. ImageJ/Fiji calibration.
5. Zeiss LSM calibration.
6. tifffile-shaped JSON physical sizes with explicit units.
7. TIFF X/Y resolution tags with an explicit physical resolution unit.

Each axis is resolved independently. Meaningful discrepancies require a decision. Two spacings are compatible if their difference is within 0.1% of the larger value or 10⁻⁹ µm, whichever is greater. The same tolerance applies to Z-plane intervals. To derive Z spacing, every channel/timepoint with calibrated positions must contain one position per reported Z index. Its positions must be monotonic, and the absolute intervals must agree with the median interval across usable groups. Irregular or repeated Z positions cannot define a uniform step. The dialog reports the problem and allows an explicit constant spacing if scientifically justified.

OME `PhysicalSize*` defaults to µm when the corresponding unit is omitted. OME plane position units default to a reference frame, which does not provide physical lengths. Supported length units include nm, µm (both µ and μ), mm, cm, and m. TIFF resolution values are pixels per unit, so the reader divides the physical unit by the resolution. It accepts explicit inch and centimeter tags and the DNG millimeter and micrometer codes used by some writers, including NuCytoSeg. TIFF tags with omitted or unitless calibration contribute no physical spacing unless an ImageJ header defines the physical unit for the selected hyperstack.

OME channels are bound to their series through the corresponding TIFF IFDs. ImageJ plane labels are used when each channel has the same label across all its Z planes and timepoints. Shaped JSON supports `Channel.Name` or `channel_names` with one entry per channel. The importer preserves channel order, original names, and available OME wavelength, color, and fluorophore values. Missing names use **Channel N**. Names that collide in the analysis configuration receive a distinct display name. No marker identity is inferred from wavelengths. TIFF acquisition tags, OME acquisition and objective information, and supported ImageJ and LSM fields are included when present. Optional metadata warnings do not interrupt a calibrated import.

Project checkpoints and scientific analysis exports record the original and resolved axes, series, candidates, units, diagnostics, and per-axis resolution decisions. If calibration changes later, the original import record stays available alongside the working calibration. Initial import and subsequent calibration changes use the same project calibration for the viewer, sampling, and scientific procedures.

### Format limits

- Native Leica LIF uses the existing Leica importer. Leica-exported TIFFs are supported through their readable OME, ImageJ, shaped, or standard TIFF metadata. Proprietary Leica TIFF fields without a supported format mapping require manual calibration.
- Multi-file and companion-metadata OME-TIFF datasets require a self-contained export first. Incomplete TIFF pixel data cannot be repaired in the resolution dialog.
- The scientific model uses a uniform, acquisition-local voxel grid. The first recorded OME plane position, Z positions used to assess spacing, and exact TIFF export translations are retained as provenance when available. Imports do not establish registration in a shared stage coordinate system or reconstruct irregular Z grids.
- Image axes outside TCZYX require an explicit interpretation if they contain more than one element. A layout that genuinely contains extra non-singleton axes must be exported as a supported stack first.

## Manual validation checklist

Use a known calibration for each acquisition. On macOS and Windows, repeat the dialog checks in light and dark modes at normal and increased text/display scaling. Confirm that the diagnostics and footer remain reachable after resizing, that µm and µm³ render, and that the keyboard can reach every input and action.

- [ ] **Leica.** Open a representative LIF file and select the intended series. Open its LAS X OME-TIFF export and compare series dimensions, X/Y/Z spacing, channel order, and pixel values. For a plain TIFF export, compare any detected spacing to LAS X and supply missing values from the acquisition record.
- [ ] **Fiji.** Save a hyperstack with unequal X/Y calibration and known Z spacing. Reopen it in NuCytoSeg and verify calibration, channel order, and voxel values. Include a file with per-channel labels repeated across all Z planes. Test a copy without Z spacing and confirm that only Z needs an entry.
- [ ] **OME-TIFF.** Use a file with multiple independent series and a pyramid level. Select a secondary series and compare its own channels, units, shape, and scale against the acquisition software. Test partial metadata and a conflict between OME and TIFF resolution. Confirm that cancel preserves the active project and that choosing a candidate preserves both alternatives in the metadata report.
- [ ] **NuCytoSeg exports.** Reopen an OME-TIFF intensity export, an ImageJ TIFF export, and an exact TIFF generated for a type outside OME's pixel type set. Compare spacing, shape, names, dtype, and representative pixels against each export. Save and reopen a manually resolved native project and confirm that its series, viewer scale, report, and working calibration persist. Verify that scientific export records the original resolution decisions as well as the current calibration.
