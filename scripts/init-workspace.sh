#!/usr/bin/env bash
# init-workspace.sh - create the per-session artifact tree. Never overwrites anything.
#
#   init-workspace.sh [DIR]        (default: ./performance-testing)
#
# Creates test-plans/ config/ data/ scripts/ results/ reports/ documentation/ and a
# .gitignore that keeps raw results, test data and secrets out of version control.
set -euo pipefail

WS="${1:-performance-testing}"
case "$WS" in -h|--help) sed -n '2,7p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;; esac

for d in test-plans config data scripts results reports documentation; do
  mkdir -p "$WS/$d"
done

if [[ ! -e "$WS/.gitignore" ]]; then
  cat > "$WS/.gitignore" <<'EOF'
# Raw results and generated dashboards are large and reproducible
results/
reports/
# Test data may contain account credentials or personal data
data/*
!data/.gitkeep
!data/*.example.csv
# Never commit secrets
.env
*.env
*secret*
*.pem
*.key
*.jks
*.p12
EOF
  echo "created $WS/.gitignore"
else
  echo "kept existing $WS/.gitignore"
fi
[[ -e "$WS/data/.gitkeep" ]] || : > "$WS/data/.gitkeep"

echo "workspace ready: $WS"
echo "  test-plans/     JMX plans            config/   workload profiles, safety caps, criteria"
echo "  data/           CSV test data        results/  one directory per run (never overwritten)"
echo "  reports/        HTML dashboards      documentation/  requirements, test plan, reports"
