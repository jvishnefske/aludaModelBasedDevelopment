# Aluda Model-Based Development - Makefile
# Python project targets for testing, coverage, linting, and cleanup

.PHONY: all test coverage lint clean install help

# Default target
all: lint test

# Install dependencies
install:
	pip install -e .
	pip install pytest pytest-cov ruff

# Run tests with pytest
test:
	pytest tests/ -v

# Run tests with coverage
coverage:
	pytest tests/ --cov=src/aluda --cov-report=xml --cov-report=html --cov-report=term-missing

# Lint with ruff
lint:
	ruff check src/ tests/ thermostat_logic.py rk45_solver_logic.py

# Format code with ruff
format:
	ruff format src/ tests/ thermostat_logic.py rk45_solver_logic.py

# Clean build artifacts and caches
clean:
	rm -rf __pycache__ .pytest_cache .ruff_cache
	rm -rf src/**/__pycache__ tests/__pycache__
	rm -rf .coverage coverage.xml htmlcov/
	rm -rf *.egg-info build/ dist/
	rm -rf generated_code/
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true

# Help target
help:
	@echo "Aluda Model-Based Development - Available targets:"
	@echo ""
	@echo "  make install   - Install project dependencies"
	@echo "  make test      - Run pytest test suite"
	@echo "  make coverage  - Run tests with coverage report"
	@echo "  make lint      - Run ruff linter"
	@echo "  make format    - Format code with ruff"
	@echo "  make clean     - Remove build artifacts and caches"
	@echo "  make all       - Run lint and test (default)"
	@echo "  make help      - Show this help message"
