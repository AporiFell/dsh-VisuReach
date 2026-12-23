#!/usr/bin/env bash
# Run from repository root. Credentials are read by the Python client only.
set -euo pipefail
action=${1:-check}
data=${DATA_ROOT:-/workspace/data}
out=${OUT_ROOT:-/workspace/qa}
scorers=${SCORERS:-/workspace/qa-scorers}
names=(longvideobench video-mme mlvu)
questions=("$data/LongVideoBench/lvb_val.json" "$data/videomme/test.parquet" "$data/mlvu/json")
media=("$data/LongVideoBench/videos" "$data/videomme/data" "$data/mlvu/video")
refs=("$scorers/lmms_eval/tasks" "$scorers/eval_your_results.py" "$scorers/choice_bench.py")
case "$action" in
  check|run|official) ;;
  *) echo 'usage: bash benchmark/suite.sh [check|run|official]' >&2; exit 2 ;;
esac
limit=()
if [[ -n ${LIMIT:-} ]]; then limit=(--limit "$LIMIT"); fi
if [[ "$action" == run ]]; then
  : "${MODEL:?Set MODEL to the DeepSeek model ID}" "${MODE:?Set MODE to vision or text}"
  : "${DEEPSEEK_API_KEY:?Set DEEPSEEK_API_KEY securely in environment settings}"
fi
# Check every input before the first paid call.
if [[ "$action" != official ]]; then
  for i in 0 1 2; do
    python -m benchmark check "${questions[i]}" --media "${media[i]}" --dataset "${names[i]}" "${limit[@]}"
  done
fi
for i in 0 1 2; do
  target="$out/${names[i]}"
  if [[ "$action" == run ]]; then
    python -m benchmark run "${questions[i]}" --media "${media[i]}" --dataset "${names[i]}" \
      --model "$MODEL" --mode "$MODE" --config "${VR_CONFIG:-/workspace/visureach.json}" \
      --image-transport "${IMAGE_TRANSPORT:-inline}" \
      --condition "${ARM:-B}" --max-calls "${MAX_CALLS:-8}" --timeout "${TIMEOUT:-600}" \
      --out "$target" --resume "${limit[@]}"
  elif [[ "$action" == official ]]; then
    python -m benchmark official "$target" --scorer "${refs[i]}"
  fi
done
