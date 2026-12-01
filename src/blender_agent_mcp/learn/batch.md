# Structured operation batches

Read learn://start and every domain used inside the batch, then learn://batch.
Each step is {operation, arguments}; use the same discovered contracts as individual
calls. The server validates every step's JSON schema and learning access before any
step is submitted. Up to 200 steps run under one Blender undo boundary. Dependent
operations execute sequentially. Avoid long batches if Blender responsiveness matters.

dry_run checks schemas/signatures only. It cannot validate references to objects
created by later or earlier steps, nor guarantee a handler succeeds. Batches are
NOT transactions. A failure returns complete=false, completed results, failed_index,
and remaining count. The failed handler can itself have changed state. Inspect and
resume only necessary work; never rerun a whole partially completed batch blindly.
Save a checkpoint first. Pending jobs must be polled with blender_job.

No recursive batches, Python fallback, external provider work, or lifecycle/file
operators. For successful batches, complete=true. Do not confuse bridge ok=true
with full batch success: inspect data.complete.
