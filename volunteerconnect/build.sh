#!/usr/bin/env bash
# Render build script (run with: bash build.sh)
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --no-input
# Safety net: creates the planner migration only if you forgot to commit it (normally prints "No changes detected").
python manage.py makemigrations planner --no-input
python manage.py migrate --no-input
if [ "$SEED_DEMO" = "true" ]; then
  python manage.py seed_data
fi
