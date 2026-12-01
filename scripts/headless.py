"""Development bridge for isolated tests. Never loads the user's startup file."""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
import blender_agent

blender_agent.start(port=int(os.environ.get("BLENDER_AGENT_PORT", "9878")))
try:
    while True:
        blender_agent._jobs.drain()
        time.sleep(0.02)
finally:
    blender_agent.stop()
