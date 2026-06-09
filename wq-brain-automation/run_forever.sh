#!/bin/bash
# Autonomous, self-restarting overnight harvester. Stays entirely within this
# project folder. Re-launches overnight.py (which resumes from the ledger) if it
# exits before the target/deadline, so a crash never stops the hunt.
cd /home/victor/wq-brain-automation || exit 1
set -a; . ./secrets.env; set +a
source .venv/bin/activate

TARGET=50
UNTIL="11:00"               # overnight.py stops at this time (next occurrence)
HARD_STOP=$(date -d "tomorrow 12:00" +%s)

echo "===== run_forever started $(date) target=$TARGET until=$UNTIL =====" >> overnight.log
while [ "$(date +%s)" -lt "$HARD_STOP" ]; do
    python3 overnight.py --target "$TARGET" --until "$UNTIL" --workers 3 >> overnight.log 2>&1
    code=$?
    echo "===== overnight.py exited (code $code) at $(date); resuming in 90s =====" >> overnight.log
    # if it exited cleanly having reached target, overnight.py logs it; the next
    # run will simply find the pool exhausted and exit fast. Sleep avoids hammering.
    sleep 90
done
echo "===== run_forever hard-stop reached $(date) =====" >> overnight.log
