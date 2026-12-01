#!/bin/sh
# SPDX-License-Identifier: Elastic-2.0
set -eu
umask 077

case "${1-}" in
  "")
    model=/models/pilot-qwen.gguf
    length=1117320736
    digest=6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e
    source=https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf?download=true
    ;;
  ollama-qwen|ollama-qwen-stdin)
    model=/models/qwen2.5-1.5b-ollama.gguf
    length=986048512
    digest=183715c435899236895da3869489cc30ac241476b4971a20285b1a462818a5b4
    source="https://registry.ollama.ai/v2/library/qwen2.5/blobs/sha256:$digest"
    ;;
  *)
    printf 'Unknown local model selection.\n' >&2
    exit 1
    ;;
esac
partial="$model.part"
lock="$model.lock"
verify() {
  printf '%s  %s\n' "$digest" "$1" | sha256sum -c -
}
if [ -L "$model" ] || [ -L "$partial" ] || [ -L "$lock" ]; then
  printf 'The model volume contains an unexpected symbolic link.\n' >&2
  exit 1
fi
exec 9>"$lock"
if ! flock -n 9; then
  printf 'Another process is preparing the model in this volume.\n' >&2
  exit 1
fi
if [ -f "$model" ]; then
  verify "$model"
  exit
fi

if [ "${1-}" = ollama-qwen-stdin ]; then
  staged=$(mktemp /models/.gguf-import.XXXXXXXX)
  trap 'rm -f -- "$staged"' EXIT
  head -c "$((length + 1))" > "$staged"
  test "$(wc -c < "$staged")" -eq "$length"
  verify "$staged"
  chmod 0444 "$staged"
  mv "$staged" "$model"
  exit 0
fi

received=0
if [ -f "$partial" ]; then
  received=$(wc -c < "$partial")
  if [ "$received" -gt "$length" ]; then
    rm -f "$partial"
    received=0
  fi
fi
if [ "$received" -lt "$length" ]; then
  curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --connect-timeout 15 --max-time 3600 --speed-limit 16384 --speed-time 90 \
    --max-filesize "$((length - received))" --continue-at - --output "$partial" \
    "$source" || {
      status=$?
      case "$status" in
        33|36) rm -f "$partial" ;;
      esac
      exit "$status"
    }
fi
if ! verify "$partial"; then
  rm -f "$partial"
  exit 1
fi
chmod 0444 "$partial"
mv "$partial" "$model"
