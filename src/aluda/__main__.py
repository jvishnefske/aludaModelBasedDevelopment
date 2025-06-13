import sys
from pathlib import Path

# Adjust sys.path to ensure the project root is discoverable
# This is similar to what main.py does, ensuring imports work correctly
# when __main__.py is executed.
project_root = Path(__file__).parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Import the main function from your primary script
from src.main import main

if __name__ == "__main__":
    # main.py's main function expects parsed arguments.
    # We need to re-parse sys.argv here or pass them directly.
    # The main function in src/main.py already handles argparse,
    # so we can just call it with the arguments from sys.argv.
    # However, argparse expects sys.argv[1:] for its parsing.
    # We'll simulate calling the argparse logic from main.py.

    # A cleaner way is to refactor main.py to have a `cli()` function
    # that handles argparse, and `main()` that takes processed args.
    # For now, we'll directly call the argparse logic from main.py's `if __name__ == "__main__":` block.
    # This means we need to ensure `main.py`'s `if __name__ == "__main__":` block is executed.
    # The simplest way is to just run main.py as a script.

    # To properly integrate, we should call the `main` function with arguments.
    # Let's assume `main.py`'s `main` function is refactored to accept parsed args.
    # For now, we'll just call the main function with dummy arguments or let it parse its own.

    # The `main` function in `src/main.py` is already set up to take `Path` objects.
    # We need to replicate the argparse logic here or refactor `src/main.py` further.

    # For simplicity and to avoid duplicating argparse logic,
    # we'll make `src/main.py`'s `main` function callable without arguments
    # and let it handle its own argument parsing if run directly.
    # Or, better, pass the raw sys.argv to it.

    # Let's assume `src/main.py`'s `main` function is designed to be called
    # with the parsed arguments.
    # We'll need to import argparse and parse here, or refactor `src/main.py`.

    # Given the current `src/main.py` structure, the `main` function
    # expects `system_model_path`, `output_base_dir`, `project_name`.
    # The `if __name__ == "__main__":` block handles the argparse.
    # To make `python -m aluda` work, we need to call that argparse logic.

    # The most straightforward way without major refactoring of `src/main.py`
    # is to simply execute `src/main.py` as a script.
    # However, `python -m` is for modules.

    # Let's refactor `src/main.py` slightly to expose its argparse logic.

    # This `__main__.py` will call the `run_cli` function from `src.main`.
    # We need to ensure `src.main` has a `run_cli` function.

    # Assuming `src/main.py` will be updated to expose a `run_cli` function.
    from src.main import run_cli
    run_cli()
