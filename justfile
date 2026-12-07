@prod:
  uvicorn run:app --reload --port 8000
@roff-fix:
  ruff check --fix --unsafe-fixes
  ruff format
@require:
  uv export --format requirements.txt --no-dev -o requirements.txt