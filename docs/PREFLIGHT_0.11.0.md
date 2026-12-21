# LC Stencil Studio 0.11.0 Preview

## Mandatory pre-export gate
The toolbar and File > Esporta tracciati expose the same verifier. Both SVG and DXF
repeat it before allowing a destination to be selected. A failed or cancelled check
never overwrites an existing file. Original project geometry is not modified.

* Check rounded millimetre geometry before and after compensation, reject degenerate
  or self-intersecting polygons, repeated paths, same-operation intersections/touches,
  and coincident cross-operation path segments.
* For cut paths check sheet edge and residual margin, including known kerf radius;
  compare minimum clearance between distinct contours including kerf.
* For stencil mode, reconstruct even-odd removed regions in each layer, reject
  overlaps across independent removal regions and check connectivity of the
  remaining sheet after applying known kerf. Estimate thin bridges/removed regions
  using erosion and changes in component count. This is not exhaustive local
  feature-width measurement.
* Generic cut intentionally permits disconnected pieces and nested independent
  cuts; no continuous-stock or intra-contour thickness guarantee in this mode.
* Block declared PVC/vinyl/chlorinated materials; require documented machine/material
  compatibility confirmation for every verification. Names cannot identify chemical
  composition. Removed PVC from selectable presets; older LCS may still load it.
* Stencil cutting requires nonzero user-supplied minimum margin/detail based on
  material tests; no universal recommendation. Generic cutting can omit thresholds
  with explicit warnings. A zero kerf means ideal geometry, not a physical guarantee.
* Settings are reused only during the open project, reset upon reopening or changing
  sheet; confirmation is never cached. No LCS schema change.
* Fail closed on missing geometry dependencies or bounded-complexity limits.
* Line engraving and cut crossings are warned; overlapping segments are blocked.
  Machine settings, operation order, fixtures and actual physical performance are
  not certified by this check.

## Release validation
Core synthetic geometries, headless Qt export tests, existing portable project and
SVG/DXF regressions, Linux/Windows CI and packaged smoke tests. Real workstation,
LightBurn import and physical laser tests remain separate deliverables.
