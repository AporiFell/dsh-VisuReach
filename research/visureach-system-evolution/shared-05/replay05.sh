#!/usr/bin/env bash
# Run from this checkout with a pinned venv and three previously prepared inputs.
set -euo pipefail
umask 077
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../../.." && pwd)"
: "${Q5_EW:?set Q5_EW}" "${Q5_PL:?set Q5_PL}" "${MEDIA:?set MEDIA}"
export Q5_EW="$(realpath "$Q5_EW")" Q5_PL="$(realpath "$Q5_PL")" MEDIA="$(realpath "$MEDIA")"
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export SHARED_PYTHON="$(command -v python)"
test -z "${PYTHONOPTIMIZE:-}"
test "$(git -C "$Q5_EW" rev-parse HEAD)" = 323df669bb806984e18c25b3a75756504d646491
test "$(git -C "$Q5_PL" rev-parse HEAD)" = 9e212088c930bce2e02d24ef74dbc337ab0a0726
mkdir "${1:?give a fresh, external directory}"
work="$(realpath "$1")"
out="$work/results"
export TMPDIR="$work/tmp"
mkdir "$out" "$TMPDIR"
cd "$here"
python -B originals05.py "$MEDIA"
git -C "$root" worktree add --detach "$work/rc4" 0199b3f23847a7d263353f0034f9a7e7a5f9cb33
git -C "$root" worktree add --detach "$work/old" b82e8f651df7fe3b456a064e623807f571833916
package_plugin() {
  local folder="$1" target="$2" archive
  mkdir "$target"
  archive="$(cd "$folder" && npm pack --ignore-scripts --silent --pack-destination "$target")"
  tar -xzf "$target/$archive" -C "$target"
}
package_plugin "$work/old" "$work/s04"
package_plugin "$root" "$work/s05"
export RC="$work/rc4/video_observer_offline060"
export S04="$work/s04/package/video_observer_offline060"
export S05="$work/s05/package/video_observer_offline060"
export SHARED_PLUGIN="$S05"
(
  cd ../shared-04
  python -S -B - <<'PY'
from checkpoint04 import check_package, Path, seal, PRODUCT
import os
package = Path(os.environ['S05'])
check_package(package.parent)
assert seal(package/'python/index_video.py') == seal(PRODUCT/'python/index_video.py')
PY
)
python -B inventory05.py > "$out/streams.json"
run_controls() {
  taskset -c 0 python -B multi05.py > "$out/multi.jsonl"
  taskset -c 0 python -B layout05.py > "$out/layout.jsonl"
  taskset -c 0 python -B ../shared-04/controls04.py > "$out/controls.jsonl"
  taskset -c 0 python -B ../shared-04/scope04.py > "$out/scope.json"
  taskset -c 0 python -B ../shared-04/fallback04.py > "$out/fallback.jsonl"
  taskset -c 0 node ../shared-04/lifecycle04.mjs > "$out/lifecycle.json"
  taskset -c 0 python -B lazy05.py > "$out/lazy.jsonl"
  taskset -c 0 python -B init05.py > "$out/init.jsonl"
  taskset -c 0 python -B long05.py > "$out/long.jsonl"
  taskset -c 0 python -B repair05.py > "$out/repair.jsonl"
}
run_controls &
extra=$!
python -B schedule05.py control "$work/formal"
python -B schedule05.py candidate "$work/formal"
python -B interleave05.py "$work/interleave"
cat "$work"/interleave/*.jsonl > "$out/interleave.jsonl"
wait "$extra"
taskset -c 1-5 python -B reverse05.py > "$out/reverse.jsonl"
for mode in rc4 04 05; do
  cat "$work/formal/$mode"-*.jsonl > "$out/$mode.jsonl"
done
python -B tail05.py "$out" > "$out/tail.jsonl"
python -S -B checkpoint05.py --results "$out" --emit > "$work/CHECKPOINT.json"
printf 'Fresh reconciliation saved in %s\n' "$work/CHECKPOINT.json"
python -S -B paired05.py "$out" > "$work/paired.csv"
