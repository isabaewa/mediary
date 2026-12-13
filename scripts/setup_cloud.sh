#!/usr/bin/env bash
# Подготовка Linux-окружения разработки; личная база данных не переносится.
set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"

python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
npm ci
npx playwright install --with-deps chromium

.venv/bin/python manage.py check
.venv/bin/python -m ruff check .
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test diary.tests
MEDIARY_BROWSER_CHANNEL=chromium .venv/bin/python manage.py test browser_tests
