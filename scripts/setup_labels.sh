#!/usr/bin/env bash
# Create the labels the forms and workflows use. Run once after creating the repository:
#   gh auth login && bash scripts/setup_labels.sh OWNER/REPO
set -euo pipefail
R="${1:?usage: setup_labels.sh OWNER/REPO}"
gh label create working-on          --repo "$R" --color e4002b --description "I'm working on this (notice)" --force
gh label create inactive            --repo "$R" --color bdbdbd --description "Notice with no update for 90 days" --force
gh label create submission          --repo "$R" --color 111111 --description "Form submission, becomes a pull request" --force
for k in result ai-output exposition paper status; do
  gh label create "submission:$k" --repo "$R" --color 666666 --force
done
