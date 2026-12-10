#!/usr/bin/env bash
# Downloads datasets locally. Never commit them (see .gitignore).
# Kaggle credentials, your own, never in this repo (any one of):
#   ~/.kaggle/access_token (new KGAT_ API token), the KAGGLE_API_TOKEN variable,
#   ~/.kaggle/kaggle.json (legacy username + key), or KAGGLE_USERNAME + KAGGLE_KEY.
# WITH_FRAUD=1 also downloads the tabular fraud CSV; ONLY_FRAUD=1 downloads only that (skips the 2.35 GB VehiDE).
set -euo pipefail
cd "$(dirname "$0")/.."

KAGGLE=kaggle
[ -x .venv/bin/kaggle ] && KAGGLE=.venv/bin/kaggle
if ! command -v "$KAGGLE" >/dev/null; then
  echo "kaggle CLI not found: .venv/bin/pip install -r eval/requirements.txt (or pip install kaggle)" >&2; exit 1
fi
if [ ! -f "$HOME/.kaggle/access_token" ] && [ -z "${KAGGLE_API_TOKEN:-}" ] \
   && [ ! -f "$HOME/.kaggle/kaggle.json" ] && [ -z "${KAGGLE_USERNAME:-}" ]; then
  echo "No Kaggle credentials: put your API token in ~/.kaggle/access_token (chmod 600)," \
       "or set KAGGLE_API_TOKEN, or use a legacy ~/.kaggle/kaggle.json." >&2; exit 1
fi

if [ "${ONLY_FRAUD:-0}" != "1" ]; then
  # VehiDE (Apache 2.0, ~2.35 GB): main image dataset, see database/vehide/README.md
  "$KAGGLE" datasets download -d hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection -p database/vehide --unzip
  echo "VehiDE annotation files:"; find database/vehide -maxdepth 2 -name '*.json' | head
fi

# Vehicle Insurance Claim Fraud Detection (CC0): tabular fraud model (eval/fraud_tabular.py)
if [ "${WITH_FRAUD:-0}" = "1" ] || [ "${ONLY_FRAUD:-0}" = "1" ]; then
  mkdir -p database/fraud
  "$KAGGLE" datasets download -d shivamb/vehicle-claim-fraud-detection -p database/fraud --unzip
  ls -l database/fraud
fi
echo done.
