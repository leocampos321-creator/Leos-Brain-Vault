#!/bin/bash
# ⚽ Soccer Highlight Tagger
#
# Usage: ./tag_highlights.sh [folder_path]
#   - Pass a folder path as an argument, or drag a folder onto the terminal
#   - If no argument given, you'll be prompted to enter/drag one
#
# Color coding (visible as colored dots in Finder):
#   🔴 Red    = Goal
#   🟠 Orange = Assist
#   🟡 Yellow = Shot / Attempt
#   🟢 Green  = Defense (tackle, clearance, interception)
#   🔵 Blue   = Key Pass / Build-up play
#   🟣 Purple = Skill / Dribble
#   ⚫ Gray   = Other

if [ -n "$1" ]; then
    FOLDER="$1"
else
    echo ""
    echo "  Drag a folder here (or paste the path), then press Enter:"
    echo ""
    read -rp "  > " FOLDER
fi

# Strip quotes that drag-and-drop sometimes adds
FOLDER="${FOLDER%\"}"
FOLDER="${FOLDER#\"}"
FOLDER="${FOLDER%\'}"
FOLDER="${FOLDER#\'}"

# Trim trailing whitespace / slash
FOLDER="${FOLDER%/}"
FOLDER="$(echo -e "${FOLDER}" | sed 's/[[:space:]]*$//')"

if [ ! -d "$FOLDER" ]; then
    echo ""
    echo "  ⚠️  Not a valid folder: $FOLDER"
    exit 1
fi

apply_tag() {
    local file="$1"
    local label="$2"
    local color_code="$3"
    python3 -c "
import plistlib, subprocess
filepath = '''$file'''
label   = '''$label'''
code    = '''$color_code'''
tags = [label + '\n' + code]
data = plistlib.dumps(tags, fmt=plistlib.FMT_BINARY)
hex_data = data.hex()
subprocess.run(['xattr', '-wx', 'com.apple.metadata:_kMDItemUserTags', hex_data, filepath], check=True)
"
}

clear_tags() {
    local file="$1"
    xattr -d com.apple.metadata:_kMDItemUserTags "$file" 2>/dev/null
    osascript -e "set theFile to POSIX file \"$file\" as alias
tell application \"Finder\" to set label index of theFile to 0" 2>/dev/null
}

close_quicktime() {
    osascript -e 'tell application "QuickTime Player"
        close every document saving no
    end tell' 2>/dev/null
}

# ── Start ──────────────────────────────────────────────────────────────────
clear
echo ""
echo "  ⚽  Soccer Highlight Tagger"
echo "  ══════════════════════════════════════════"
echo "  Folder: $(basename "$FOLDER")"
echo ""
echo "  Each clip opens in QuickTime. Watch it,"
echo "  then pick a tag. Tags appear as colored"
echo "  dots next to the filename in Finder."
echo "  ══════════════════════════════════════════"
echo ""
read -rp "  Press Enter to start..."

shopt -s nullglob
videos=("$FOLDER"/*.mp4)

if [ ${#videos[@]} -eq 0 ]; then
    echo ""
    echo "  ⚠️  No .mp4 files found in folder."
    exit 1
fi

total=${#videos[@]}
count=0

for video in "${videos[@]}"; do
    count=$((count + 1))
    filename=$(basename "$video")

    clear
    echo ""
    echo "  ⚽  Clip $count of $total"
    echo "  ──────────────────────────────────────────"
    echo "  $filename"
    echo "  ──────────────────────────────────────────"
    echo ""
    echo "  Opening in QuickTime..."
    open -a "QuickTime Player" "$video"
    sleep 1.5

    echo ""
    echo "  What type of highlight is this?"
    echo ""
    echo "    1)  🔴  Goal"
    echo "    2)  🟠  Assist"
    echo "    3)  🟡  Shot / Attempt"
    echo "    4)  🟢  Defense"
    echo "    5)  🔵  Key Pass / Build-up"
    echo "    6)  🟣  Skill / Dribble"
    echo "    7)  ⚫  Other"
    echo ""
    echo "    c)  Clear existing tags"
    echo "    s)  Skip"
    echo "    q)  Quit"
    echo ""
    read -rp "  Enter choice: " choice

    close_quicktime

    case "$choice" in
        1) apply_tag "$video" "Goal"    "6" && echo "  ✅  Tagged: 🔴 Goal" ;;
        2) apply_tag "$video" "Assist"  "7" && echo "  ✅  Tagged: 🟠 Assist" ;;
        3) apply_tag "$video" "Shot"    "5" && echo "  ✅  Tagged: 🟡 Shot" ;;
        4) apply_tag "$video" "Defense" "2" && echo "  ✅  Tagged: 🟢 Defense" ;;
        5) apply_tag "$video" "Pass"    "4" && echo "  ✅  Tagged: 🔵 Pass" ;;
        6) apply_tag "$video" "Skill"   "3" && echo "  ✅  Tagged: 🟣 Skill" ;;
        7) apply_tag "$video" "Other"   "1" && echo "  ✅  Tagged: ⚫ Other" ;;
        c) clear_tags "$video"              && echo "  🗑️   Tags cleared" ;;
        s) echo "  ⏭️   Skipped" ;;
        q)
            echo ""
            echo "  👋  Stopped at clip $count of $total."
            exit 0
            ;;
        *)  echo "  ⚠️   Invalid — skipped" ;;
    esac

    sleep 0.8
done

echo ""
echo "  ══════════════════════════════════════════"
echo "  ✅  Done! All $total clips processed."
echo "  Open Finder to see the colored tags."
echo "  ══════════════════════════════════════════"
echo ""
