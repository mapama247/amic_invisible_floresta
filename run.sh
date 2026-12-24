#!/bin/bash

PARTICIPANTS_FILE="./participants/adults.yaml"
TEMPLATE_FILE="./templates/amic_invisible_adults.txt"

# PARTICIPANTS_FILE="./participants/kids.yaml"
# TEMPLATE_FILE="./templates/caga_tio_nens.txt"

python run.py \
  --template "$TEMPLATE_FILE" \
  --participants "$PARTICIPANTS_FILE" \
  --dry_run
  # --dev_run
