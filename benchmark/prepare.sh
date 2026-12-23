#!/usr/bin/env bash
# Retrieve pinned evaluator sources only. No video, model or Python package download.
set -euo pipefail
dest=${1:?Specify an external scorer directory}
mkdir -p "$dest"
dest=$(realpath "$dest")
fetch_source() {
  local repo=$1 rev=$2 file=$3 target=$4 expected=$5
  if [[ ! -e "$dest/$target" ]]; then
    local tmp
    tmp=$(mktemp -d "$dest/.fetch.XXXXXX")
    git init --quiet --bare "$tmp/repo"
    git -C "$tmp/repo" remote add origin "https://github.com/$repo.git"
    git -C "$tmp/repo" config remote.origin.promisor true
    git -C "$tmp/repo" fetch --quiet --no-tags --depth=1 --filter=blob:none origin "$rev"
    git -C "$tmp/repo" show "$rev:$file" > "$tmp/source"
    echo "$expected  $tmp/source" | sha256sum --check
    mkdir -p "$(dirname "$dest/$target")"
    mv -n "$tmp/source" "$dest/$target"
    rm -rf -- "$tmp"
  fi
  echo "$expected  $dest/$target" | sha256sum --check
}
fetch_source thanku-all/parse_answer afd52cfe3dde5b3685e0d4f760c10c756860c758 \
  eval_your_results.py eval_your_results.py 5ab5d0304b61f6285d75553cdb46377f2f29cba84963bd7879cc2efa435d46c3
fetch_source JUNJIE99/MLVU bc1a68d1efbcdb949a20a83677e1e8b4ec9f3e79 \
  evaluation/multiple_choice_evaluation/choice_bench.py choice_bench.py 82ba60a85196a99bf48a2c175592bc24ff869ae13fb43cf299f6a48eaeab7ae9
lmms=EvolvingLMMs-Lab/lmms-eval
rev=b328f2b282eca509fe9f78a15b29748cf48a404a
utils=lmms_eval/tasks/longvideobench/utils.py
helper=lmms_eval/tasks/_task_utils/mcq_extract.py
fetch_source "$lmms" "$rev" "$utils" "$utils" f9d3c371568bc1e0b23d6ade135096e91ee3d3b53a80d9115814cfbe51be003c
fetch_source "$lmms" "$rev" "$helper" "$helper" a0936db7e1ca3f81b872efd46b46f8f609bae4c03a08a1e32b120636af4e9865
