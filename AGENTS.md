# Project rules

The user's top rule: everything is dynamic and modular. Never embed a particular
scene's collection/object names, dimensions, layout, part types, or manufacturing
assumptions in implementation, defaults, fixtures copied from a real scene, or prompts.

- Discover the current scene and Blender capabilities. Accept roles, selections,
  measurements, tolerances, and policies as explicit data.
- Add capabilities through domain modules with structured contracts. An agent
  should not write Python for an operation we already support.
- Use learn:// resources for progressive discovery. Never expose the entire tool
  catalog at startup. Require the relevant guide before enabling a domain.
- Provider integrations are replaceable adapters. No embedded credentials.
- Any Python fallback is explicit, opt-in, and records the missing capability.
- Runtime RNA schemas are the authority for Blender settings and enums.
- Never claim geometry inspection proves printed fit. Report units, assumptions,
  numerical limitations, and evidence. Do not silently choose a printer tolerance.
- Validate all inputs before mutations where possible. Report partial changes or
  rollback failures honestly. Never silently rerun a timed-out mutation.
- Preserve provenance and licenses for any reused source. Do not describe a
  technique as proven merely because it appears in another repository.
- Run meaningful tests in a separate Blender process with synthetic geometry.
  Never use the user's active project as a disposable test scene.

