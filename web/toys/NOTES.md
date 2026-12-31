# Live morphogenesis toys

Open through `python3 explore.py --no-open --port 0` at the printed loopback origin:

- `/web/toys/growth.html` — differential growth, surface brush, camera, three views.
- `/web/toys/cortex.html` — bonded soft core and growing cortex, thickness/modulus controls.
- Add `?embed=1` to either page for a compact canvas and controls without navigation, title or footer. No cross-frame API or network connection is needed. Allow iframe scrolling at narrow widths; a 900 × 650 or wider frame keeps controls beside the canvas. On narrow frames controls move underneath. Embed captions still identify the approximations.

All assets are local standard ES modules. No npm, build, CDN, stored frames, textures or fonts. Growth requires WebGL 2 and displays an explicit failure message if unavailable; cortex uses Canvas 2D. Reduced-motion preference starts paused. Hidden tabs and offscreen canvases stop advancing. Fixed substep counts and per-frame work budgets cap work without accumulating real-time backlog; simulation speed depends on device performance and is not physical time.

## Mechanisms and conventions

`growth-sim.mjs` is the single implementation of the live 3D sheet. Coordinates and time are dimensionless. An initially nearly flat, radius-one triangular disk has a small anchored central patch. Independent seeded height perturbations break symmetry. Edge rest lengths grow with a material-radius-dependent field plus the inherited painted scalar. The brush changes that scalar at currently hit surface points; it does not push vertices. Elastic forces are edge springs (18) and dihedral hinges (preset bending stiffness × initial spacing²); the ear preset has a nonzero natural hinge curvature. A mild free-rim curve tension suppresses sawtooth edges.

Every 16 substeps a bounded set of long current/natural edges splits conformingly across both incident triangles. New half-edges and triangle medians inherit the old intrinsic lengths. Quality flips unfold the two reference triangles to compute a new intrinsic diagonal, rather than resetting springs to the current deformed shape. Material coordinates, paint and velocities interpolate on splits. The soft nonlocal vertex repulsion uses a spatial hash and excludes two mesh-neighbor rings. It cannot certify triangle–triangle nonintersection or finite thickness. Turn it off for a permissive comparison. Growth stops at the step or mesh budget; relaxation continues. Budgets are 2400 faces on narrow screens / 3600 on wider screens. The renderer fits live geometry by changing camera distance isotropically; its smooth shading changes only normals, never vertex positions.

`cortex-sim.mjs` is the single implementation of the live 2D model. A radius-one disk has 80 angular sectors, four radial core layers and four cortex layers (1200 triangles). The cortex thickness is a fraction of the reference radius; interface nodes are shared, so the layers are bonded. The center and outer boundary are free, with no skull, imposed fold, radial pressure or prescribed wavelength. The only initial asymmetry is a small broadband perturbation in the stress-free reference geometry.

For each element, `Fe = Ds Dm^-1 G^-1`. Core `G = I`; cortex `G = I + (g−1) t tᵀ`, with reference tangent t and g ramping from 1 to 1.9 over 7500 substeps. The compressible 2D Neo-Hookean energy per grown reference area is

`W = μ/2 (tr(FeᵀFe) − 2 − 2 log J) + K/2 (log J)²`, `J = det Fe`, `K = 5μ`.

The core shear modulus is 1 and the cortex modulus is the slider's ratio. Damped explicit forces are the analytic energy gradient, with lumped mass. The complete proposed displacement is backtracked until every signed material area exceeds 8% of its initial area, or the step is rejected. This preserves local orientation but does not certify global injectivity. A spatially binned outer boundary point–segment penalty responds to close nonadjacent segments; it is soft contact, not a continuous collision certificate. Strain color is `sqrt(max(0, tr(FeᵀFe)/J − 2))`. Material and mesh views use the actual polygonal boundary/interface; no display smoothing invents folds.

Thickness changes restart from the same seeded reference perturbation, preserving a matched comparison. Wavelength and amplitude emerge from finite mesh, growth, stiffness and relaxation; amplitude need not vary monotonically with thickness. This is a qualitative browser approximation inspired by the supplied differential-growth and Tallinen-type offline solvers, not their exact 3D constitutive law, time integration, contact guarantees, tissue fit or convergence evidence. It does not alter or reuse the archived research data.

## Lightweight verification

First `uv sync --locked`, then:

```
uv run --locked pytest -q tests/test_explore.py tests/test_toys.py
node web/toys/check-physics.mjs
```

The Node check runs live steps, checks finite coordinates, actual triangle areas and topology independently of reported stats, verifies growing mesh counts and height variance in each growth preset with repulsion on/off, measures a matched thin/medium/thick cortex experiment using actual boundary coordinates, probes slider extremes, checks the no-growth equilibrium and finite-differences the FEM energy gradient. It reports numerical measurements as JSON. These are finite probes, not a global stability proof. Python checks the real entry-point server and every local asset/import. Browser rendering/interaction needs a separate short manual probe; the headless numerical checks do not prove visual quality or device-independent frame rates.
