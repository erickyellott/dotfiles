#!/usr/bin/env bash
# Claude Code status line
# Row 1: thread name  dir-name  model
# Row 2: ctx bar  5h/7d quota bars (sub) or cost (api key)

input=$(cat)

CYAN=$'\033[96m'
GREEN=$'\033[92m'
YELLOW=$'\033[93m'
RESET=$'\033[0m'
SEP='│'

# Filled segments are a colored background with dark text; the unfilled track is neutral gray with light text.
TRACK=$'\033[97;100m'

LABEL_CTX=$'\033[94m'
FILL_CTX=$'\033[30;104m'
LABEL_QUOTA=$'\033[95m'
FILL_QUOTA=$'\033[30;105m'

BAR_WIDTH=8

# Renders "label [  42%  ]" as a bar whose fill tracks the percentage. An empty pct renders an empty bar with no number.
meter() {
  local label=$1 pct=$2 label_color=$3 fill=$4 text pad content filled
  if [ -n "$pct" ]; then
    pct=$(printf '%.0f' "$pct")
    [ "$pct" -gt 100 ] && pct=100
    [ "$pct" -lt 0 ] && pct=0
    text="${pct}%"
  else
    pct=0
    text=""
  fi

  # Center the number in the track, then color the leading cells as filled.
  pad=$(( (BAR_WIDTH - ${#text}) / 2 ))
  printf -v content '%*s%s%*s' "$pad" "" "$text" "$(( BAR_WIDTH - pad - ${#text} ))" ""

  filled=$(( (pct * BAR_WIDTH + 50) / 100 ))
  # Any usage at all should show as at least one cell, so 0% stays distinct.
  [ "$filled" -eq 0 ] && [ "$pct" -gt 0 ] && filled=1

  printf '%s%s%s %s%s%s%s%s' "$label_color" "$label" "$RESET" \
    "$fill" "${content:0:filled}" \
    "$TRACK" "${content:filled}" "$RESET"
}

# Keep just the family: "Opus 5 (1M context)" -> "opus", "Haiku 4.5" -> "haiku".
model=$(echo "$input" | jq -r '.model.display_name' |
  sed -e 's/ *([^)]*)//g' -e 's/ *[0-9][0-9.]*$//' | tr '[:upper:]' '[:lower:]')
dir=$(basename "$(echo "$input" | jq -r '.workspace.current_dir')")

# The name set with /rename or `pins rename`, else Claude's own title. A new name
# reaches an open session with its next message.
name=$(echo "$input" | jq -r '.session_name // empty')
[ "${#name}" -gt 32 ] && name="${name:0:31}…"
[ -n "$name" ] && name="${GREEN}${name}${RESET} ${SEP} "

used_pct=$(echo "$input" | jq -r '.context_window.used_percentage // empty')
ctx=$(meter "ctx" "$used_pct" "$LABEL_CTX" "$FILL_CTX")

# Subscription sessions expose rate_limits (5h/7d quota); API key sessions don't,
# so fall back to showing accrued cost instead.
five_h=$(echo "$input" | jq -r '.rate_limits.five_hour.used_percentage // empty')
seven_d=$(echo "$input" | jq -r '.rate_limits.seven_day.used_percentage // empty')

if [ -n "$five_h" ] || [ -n "$seven_d" ]; then
  # Countdown to a window's reset, e.g. " ↻2d4h" or " ↻3h12m". resets_at may be epoch seconds or ISO 8601.
  # Prints nothing if the field is missing or unparseable.
  reset_in() {
    local reset_at reset_epoch left
    reset_at=$(echo "$input" | jq -r ".rate_limits.$1.resets_at // empty")
    [ -z "$reset_at" ] && return
    if [[ "$reset_at" =~ ^[0-9]+$ ]]; then
      reset_epoch=$reset_at
    else
      # Parsed in jq rather than date(1): GNU date -d doesn't exist on macOS. Handles fractional secs and any UTC offset.
      reset_epoch=$(jq -rn --arg t "$reset_at" '
        $t | sub("\\.[0-9]+"; "")
        | capture("^(?<dt>\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2})(?<tz>Z|[+-]\\d{2}:?\\d{2})?$")
        | (.tz // "Z" | gsub(":"; "")) as $tz
        | (.dt + "Z" | fromdateiso8601)
          - (if $tz == "Z" then 0
             else ($tz[1:3] | tonumber) * 3600 + ($tz[3:5] | tonumber) * 60
                  | if $tz[0:1] == "-" then -. else . end
             end)' 2>/dev/null)
      [[ "$reset_epoch" =~ ^[0-9]+$ ]] || return
    fi
    left=$(( reset_epoch - $(date +%s) ))
    [ "$left" -lt 0 ] && left=0
    if [ "$left" -ge 86400 ]; then
      printf ' ↻%dd%dh' $(( left / 86400 )) $(( left % 86400 / 3600 ))
    else
      printf ' ↻%dh%dm' $(( left / 3600 )) $(( left % 3600 / 60 ))
    fi
  }

  extra=""
  [ -n "$five_h" ] && extra="$(meter "5h" "$five_h" "$LABEL_QUOTA" "$FILL_QUOTA")$(reset_in five_hour)"
  [ -n "$seven_d" ] && extra="${extra:+$extra  }$(meter "7d" "$seven_d" "$LABEL_QUOTA" "$FILL_QUOTA")$(reset_in seven_day)"
else
  cost=$(echo "$input" | jq -r '.cost.total_cost_usd // empty')
  extra=$(printf '$%.2f' "${cost:-0}")
fi

# Two rows, so the bars still fit in a narrow window.
printf '%s%s%s%s %s %s%s%s\n' "$name" \
  "$YELLOW" "$dir" "$RESET" "$SEP" "$CYAN" "$model" "$RESET"
printf '%s %s %s\n' "$ctx" "$SEP" "$extra"
