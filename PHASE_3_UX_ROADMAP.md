# Phase 3 UX roadmap

## Phase 3A · Integrated scientific interface

| Milestone | Delivery |
| --- | --- |
| 3.0 | Central dark and light design system, technology evaluation and scientific state preservation. |
| 3.1 | Layout A with a horizontal validity-aware workflow, active session selection, a single embedded napari viewer, contextual tools, resizable results, layout presets and reversible Focus Mode. |
| 3.2 | Review & Proofreading with association inspection in either direction, geometry editing and manual decisions. Keep calibrated inspection, scientific validity and transaction ownership. |
| 3.3 | Welcome, interchangeable Basic and Advanced interfaces and presentation-only objectives for the supported analyses. |

The implementation report records local regression gates and native validation tasks. Both profiles use the same scientific sessions, ROI/counting rules, outputs and history.

## Phase 3B · Original scope and delivery status

- Orthogonal counting-volume workspace with synchronized XY, XZ and YZ views, optional calibrated 3D and editable tissue/guard boundaries.
- Full scientific presets and separately validated quantification of cytoplasmic objects, marker-positive fractions, cytoplasmic volume fraction and marker intensity. Document the denominator, units, validated biological interpretation and required controls for each.
- Project portability and management, scientific export profiles and expanded OME-Zarr support.
- Multiscale mask editing and native syGlass integration require separate design and validation.


The integrated delivery provides calibrated orthogonal inspection, two new descriptive measurements, versioned presets, portable native projects, export profiles and NGFF pyramids. Tissue and guard edits use the existing ROI & Counting controller. Cytoplasmic object density and marker-positive fraction await scientific definitions. Editing uses canonical full-resolution transactions. syGlass interoperability uses a verified TIFF exchange. The consolidated checklists apply to the final feature-branch revision. [Completion report](PHASE_3_INTEGRATION.md) · [Native validation](PHASE_3_NATIVE_VALIDATION.md)

## Phase 3E · Final interface refinement

Session Analysis follows the stored nuclear or cytoplasmic role. Association Analysis follows an explicitly selected pair. Both retain freely navigable workflow stages, independent Basic/Advanced profiles and optional contextual assistance. The lower dashboard presents published results. [Phase 3E handoff](PHASE_3E_CONTEXTUAL_INTERFACE.md)

Complete the consolidated native validation before deciding whether to begin Phase 4. [Native validation](PHASE_3_NATIVE_VALIDATION.md)
