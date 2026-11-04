#!/bin/bash
# Start FreeOpusClip as a website on port 7860 (the port Hugging Face Spaces expects).
# Needs the APP_PASSWORD secret; it refuses to start without one.

# Let faster-whisper find the CUDA libraries installed by pip (harmless on CPU-only hardware).
NV_LIBS=$(python - <<'PY'
import os
paths = []
for name in ("nvidia.cublas.lib", "nvidia.cudnn.lib"):
    try:
        module = __import__(name, fromlist=["x"])
        paths.append(os.path.dirname(module.__file__))
    except Exception:
        pass
print(":".join(paths))
PY
)
if [ -n "$NV_LIBS" ]; then
  export LD_LIBRARY_PATH="$NV_LIBS:${LD_LIBRARY_PATH}"
fi

exec python -m freeopusclip.gui --host 0.0.0.0 --port 7860 --no-browser
