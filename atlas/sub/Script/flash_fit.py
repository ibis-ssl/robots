# Report actual linked Flash usage using the production image builder.
from pathlib import Path
import runpy

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).with_name("build_can.py")), run_name="__main__")
