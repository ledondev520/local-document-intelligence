"""Limited resource snapshot: no process arguments, environment or configuration."""

import json

import psutil

rss = []
for process in psutil.process_iter(["name"]):
    if process.info["name"] == "llama":
        try:
            rss.append(process.memory_info().rss)
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            pass
print(
    json.dumps(
        {
            "physical_memory_bytes": psutil.virtual_memory().total,
            "swap_used_bytes": psutil.swap_memory().used,
            "llama_rss_bytes": rss,
            "scope": "Single post-probe snapshot, not peak measurement, no attribution of shared GPU/KV memory",
        }
    )
)
