import sys
from pathlib import Path

# Adjust sys.path to ensure the project root is discoverable
# This is similar to what main.py does, ensuring imports work correctly
# when __main__.py is executed.
project_root = Path(__file__).parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Import the CLI entry point function
from src.main import run_cli

if __name__ == "__main__":
    # The comments below are now outdated and can be removed or ignored.
    # They were part of the thought process for refactoring.
    # We are now directly calling the `run_cli` function.

    run_cli()
