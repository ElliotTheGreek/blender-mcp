# Image and model generation

generation_providers lists installed adapters, configured state, supported task types,
required parameters and provider documentation. No API key is bundled. Blender tools
work without a generation provider. The included Meshy adapter uses MESHY_API_KEY.
Select currently available models through parameters rather than assuming a default.

Read billing behavior before submitting: generation_start can spend credits.
Use a stable, unique request_id for each intended generation. Repeating that same id
does not charge for a new submission. If submission is uncertain after a network
failure, inspect provider history instead of blindly generating again.

Workflow:
1. Submit text_to_image, text_to_model, or image_to_model using the provider's inputs.
2. Poll generation_status until SUCCEEDED, FAILED or another terminal state.
3. A successful text-to-image remote_id can be input_task_id for image_to_model.
4. Text-to-model preview creates geometry; refine_model with preview_task_id textures it.
5. generation_fetch downloads the asset. Set import_model=true to import a successful GLB.
6. Inspect scale, topology and multiple views after import. Generated assets are not
   dimensional engineering references and should not silently replace measured parts.

The import request has a stable bridge job id. After a Blender restart, inspect the
scene before attempting to import the same generated object again. A local generation
ledger persists submission ids across MCP restarts; Blender job ids are session scoped.

Adapters are modular: supply extra provider module names in BLENDER_AGENT_PROVIDERS.
An adapter exports ADAPTER with name, configured, describe, start and status methods.
