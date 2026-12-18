#!/usr/bin/env bash
# Full migration rehearsal on the compose stack, the way it would go in
# production. Every step writes its evidence to results/.
#
#   0. legacy only           baseline
#   1. shadow                 copy of all reads to the new service, differences recorded
#   2. canary 1% -> 10% -> 50% -> 100%
#   3. rollback               one command back to Perl, timed
#   4. recalculation          both jobs with the same as_of, tables reconciled row by row
#   5. dual write             new job writes both schemas, legacy job off, reconciled again
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p results
export RATINGS_DATABASE_URL="${RATINGS_DATABASE_URL:-postgresql://ratings:ratings@localhost:5432/ratings}"
REQUESTS="${REQUESTS:-3000}"

traffic() { python scripts/traffic.py --requests "$2" --out "results/traffic-$1.json"; }
wait_http() { for _ in $(seq 1 90); do curl -sf "$1" >/dev/null && return 0; sleep 1; done; return 1; }

echo "== start"
./scripts/switch.sh legacy
docker compose up -d --build --wait postgres legacy new nginx
docker compose run --rm seed
wait_http localhost:8080/nginx-health

echo "== 0. legacy only"
traffic 0-legacy "$REQUESTS"

echo "== 1. shadow"
./scripts/switch.sh shadow
traffic 1-shadow "$REQUESTS"
sleep 2  # mirrored requests finish in the background
python scripts/shadow_report.py | tee results/shadow-report.md

echo "== 2. canary"
for step in 1 10 50 new; do
  ./scripts/switch.sh "$step"
  traffic "2-canary-$step" "$REQUESTS"
done

echo "== 3. rollback"
start=$(date +%s%N)
./scripts/switch.sh legacy
end=$(date +%s%N)
echo "{\"rollback_ms\": $(( (end - start) / 1000000 ))}" > results/rollback.json
traffic 3-rollback 500
cat results/rollback.json

echo "== 4. both recalculations at the same moment, then reconcile"
as_of=$(date -u +%Y-%m-%dT%H:%M:%SZ)
curl -sf -X POST "localhost:3001/ratings/recalculate?as_of=$as_of" | tee results/recalc-legacy.json; echo
curl -sf -X POST "localhost:8001/ratings/recalculate?as_of=$as_of" | tee results/recalc-new.json; echo
python scripts/reconcile.py --out results/reconcile-phase-a.json

echo "== 5. dual write: the new job writes both schemas"
RATINGS_DUAL_WRITE=true docker compose up -d --wait new
as_of=$(date -u -d '+1 hour' +%Y-%m-%dT%H:%M:%SZ)  # a different moment: every row changes
curl -sf -X POST "localhost:8001/ratings/recalculate?as_of=$as_of" | tee results/recalc-dual-write.json; echo
python scripts/reconcile.py --out results/reconcile-phase-b.json

echo "== done"
