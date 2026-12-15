"""Remove the MS-Agent packages DataPilot never imports, to shrink an existing .venv.

MS-Agent 1.6.0 declares torch, transformers, sentence-transformers, faiss-cpu,
moviepy, edge-tts, matplotlib and scipy as hard requirements. DataPilot imports
only LLMAgent / ToolManager / ToolBase and the DashScope adapter. Worse, the
framework reaches modelscope on import, and modelscope calls
`import torch` whenever torch is installed -- which costs ~5 s on every cold
start (see docs/启动与响应优化.md).

This script removes an explicit, reviewed list. It never guesses: no dependency
closure is computed, and anything not named below is left alone.

    python tools/slim.py          # list what would be removed
    python tools/slim.py --yes    # remove it
"""

import argparse
import subprocess
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Reviewed list: declared by MS-Agent, never imported by DataPilot.
# Keep in sync with the "not installed" note in requirements.txt.
UNUSED = [
    # deep-learning stack pulled in only through modelscope's torch probe
    "torch", "torchgen", "functorch", "nvidia-cublas-cu12", "nvidia-cuda-cupti-cu12",
    "nvidia-cuda-nvrtc-cu12", "nvidia-cuda-runtime-cu12", "nvidia-cudnn-cu12",
    "nvidia-cufft-cu12", "nvidia-curand-cu12", "nvidia-cusolver-cu12",
    "nvidia-cusparse-cu12", "nvidia-nccl-cu12", "nvidia-nvtx-cu12",
    "nvidia-nvjitlink-cu12", "triton",
    "transformers", "sentence-transformers", "tokenizers", "safetensors",
    "huggingface-hub", "hf-xet", "accelerate", "kernels",
    # MS-Agent media / retrieval / science extras
    "faiss-cpu", "moviepy", "imageio", "imageio-ffmpeg", "edge-tts",
    "matplotlib", "scipy", "sympy", "networkx", "scikit-learn", "joblib",
    "threadpoolctl", "mpmath", "kiwisolver", "cycler", "contourpy", "fonttools",
]


def _canon(name):
    import re

    return re.sub(r"[-_.]+", "-", name).lower()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Remove unused MS-Agent packages.")
    parser.add_argument("--yes", action="store_true", help="apply the removal")
    args = parser.parse_args(argv)

    installed = {_canon(dist.metadata["Name"]): dist.version
                 for dist in metadata.distributions() if dist.metadata["Name"]}
    targets = [(name, installed[_canon(name)]) for name in UNUSED if _canon(name) in installed]

    if not targets:
        print("Nothing to remove: this environment is already slim.")
        return 0

    print(f"Removing {len(targets)} packages that DataPilot never imports:")
    for name, version in targets:
        print(f"  - {name}=={version}")
    print("\nThis frees roughly 1.4 GB and removes the ~5 s torch import "
          "from the first 运行分析 click.")

    if not args.yes:
        print("\nDry run. Re-run with --yes to remove them.")
        return 0

    result = subprocess.run(
        [sys.executable, "-m", "pip", "uninstall", "-y", "--disable-pip-version-check",
         *[name for name, _ in targets]],
        cwd=ROOT,
    )
    if result.returncode:
        print("\npip reported an error; check the output above.")
        return result.returncode
    print(f"\nDone. Verify with: {sys.executable} -m pytest -q")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
