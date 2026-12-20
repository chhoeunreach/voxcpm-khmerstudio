#!/usr/bin/env bash
# Run an outside AI CLI as a team member, inside an isolated folder.
#   ask.sh <chatgpt|bionic|opencode|gemini> <work-folder> <prompt-file> [read|write]
# The work folder must be a COPY holding only the files that member needs:
# everything in it is sent to that provider. Never point this at the repo itself.
set -u
who=${1:?member}; dir=${2:?work folder}; prompt=$(cat "${3:?prompt file}") || exit 2; mode=${4:-write}
cd "$dir" || exit 2
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "Refused: $dir is inside a git repo. Copy the needed files to a separate folder." >&2; exit 2
fi
case $who in
  chatgpt)
    sb=workspace-write; [ "$mode" = read ] && sb=read-only
    # ~/.codex/config.toml defaults to a local Ollama model; use the ChatGPT login for this run only
    exec codex exec --skip-git-repo-check -s "$sb" -c model_provider=openai \
      -c model_reasoning_effort="${CHATGPT_EFFORT:-medium}" -m "${CHATGPT_MODEL:-gpt-6.2-sol}" "$prompt" </dev/null ;;
  bionic)
    # Bionic (LM Studio) on this PC: Codex CLI as the agent harness, Bionic's /v1/responses as the model.
    # Nothing leaves the PC; needs Bionic running with the model loaded (lms load qwen/qwen4-35b-a3b).
    sb=workspace-write; [ "$mode" = read ] && sb=read-only
    exec codex exec --skip-git-repo-check -s "$sb" \
      -c "model_providers.bionic={name=\"Bionic\",base_url=\"${BIONIC_URL:-http://127.0.0.1:1235/v1}\",wire_api=\"responses\"}" \
      -c model_provider=bionic -c model_reasoning_effort="${BIONIC_EFFORT:-medium}" \
      -m "${BIONIC_MODEL:-qwen/qwen4-35b-a3b}" "$prompt" </dev/null ;;
  opencode)
    edit=allow; [ "$mode" = read ] && edit=deny
    # no shell, no web, nothing outside the work folder
    printf '{"permission":{"edit":"%s","bash":"deny","webfetch":"deny","external_directory":"deny"}}\n' "$edit" > opencode.json
    exec opencode run --standalone -m "${OPENCODE_MODEL:-opencode/big-pickle}" "$prompt" </dev/null ;;
  gemini)
    # the old `gemini` CLI refuses personal Google accounts; Antigravity's CLI uses the same login
    am=accept-edits; [ "$mode" = read ] && am=plan
    agy=$(command -v agy || echo "$HOME/.gemini/bin/agy.exe")
    exec "$agy" --sandbox --mode "$am" --model "${GEMINI_MODEL:-gemini-4-hydrogen-high}" -p "No shell or terminal is available: never run commands. Use only your file viewing and editing tools, in $(pwd -W 2>/dev/null || pwd).
You cannot list folders. The files are:
$(find . -type f | sort | head -300)

$prompt" </dev/null ;;
  *) echo "Unknown member: $who" >&2; exit 2 ;;
esac
