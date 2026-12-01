#!/usr/bin/env bash
#
# Let the console drive the sounder as a systemd service.
#
#   sudo bash 20-console-control.sh [user]
#   DRY_RUN=1 bash 20-console-control.sh [user]
#
# The console's START and STOP run `systemctl start|stop
# ionozond-sounder.service` and its log pane follows the unit's journal. For
# that its user needs three things, which this sets up:
#
#   1. the unit itself, installed and enabled, reading the receiver and radio
#      address the console writes to ~/.config/dsChirp/sounder.env -- done by
#      18-install-service.sh, which this runs;
#   2. a polkit rule letting that user start, stop and restart this one unit,
#      and nothing else, without a password, from its active local session;
#   3. membership of systemd-journal, so journalctl shows the unit's lines.
#
# The user is the first argument, else whoever ran sudo. Group membership
# takes effect at the user's next login. Nothing is started.
set -u -o pipefail

DRY_RUN="${DRY_RUN:-0}"
HERE="$(cd "$(dirname "$0")" && pwd)"
OPER="${1:-${SUDO_USER:-samsung}}"
RULE=/etc/polkit-1/rules.d/50-ionozond-sounder.rules
UNIT=ionozond-sounder.service
DONE=()

say() { printf '%s\n' "$*"; }

if [ "$(id -u)" -ne 0 ] && [ "$DRY_RUN" != "1" ]; then
    say "run me with sudo, or DRY_RUN=1 to see what I would do"
    exit 1
fi
if ! getent passwd "$OPER" >/dev/null 2>&1; then
    say "*** no user $OPER on this host; name the console's user as the argument"
    exit 1
fi

echo "--- what I found -----------------------------------------------------"
say "  console user  $OPER"
say "  polkit        $(pkaction --version 2>/dev/null || echo 'not installed')"
echo

# ---- 1. the unit ----------------------------------------------------------
echo "--- 1. $UNIT (through 18-install-service.sh) ---------------"
if SUDO_USER="$OPER" DRY_RUN="$DRY_RUN" bash "$HERE/18-install-service.sh" | sed 's/^/  | /'; then
    DONE+=("installed and enabled $UNIT for $OPER, reading ~$OPER/.config/dsChirp/sounder.env")
else
    say "  *** 18-install-service.sh failed; stopping here"
    exit 1
fi
echo

# ---- 2. polkit ------------------------------------------------------------
# JavaScript rules arrived in polkit 0.106. The older .pkla files cannot name
# a unit, so on such a host the only rule available would let the user manage
# every unit on the machine -- refused here rather than granted silently.
echo "--- 2. $RULE ------------"
version=$(pkaction --version 2>/dev/null | sed -n 's/.*version \([0-9]*\)\.\{0,1\}\([0-9]*\).*/\1 \2/p')
major=${version%% *}
minor=${version##* }
if [ -z "$major" ]; then
    say "  *** polkit is not installed; the console's START will ask for root"
elif [ "$major" -eq 0 ] && [ "${minor:-0}" -lt 106 ]; then
    say "  *** polkit $major.$minor has no JavaScript rules and cannot limit a"
    say "  *** grant to one unit; not installing one. Upgrade polkit, or run"
    say "  *** START and STOP with sudo systemctl on this host."
else
    if [ "$DRY_RUN" = "1" ]; then
        say "    [dry-run] would write $RULE for $OPER"
    else
        install -d -m 0755 "$(dirname "$RULE")"
        cat > "$RULE" <<EOF
// Written by ionozond tools/host-setup/20-console-control.sh.
// Lets the console's user start, stop and restart the sounder unit, and no
// other unit, without a password -- from the station's own active desktop
// session only, where the console runs, not from a remote login.
polkit.addRule(function(action, subject) {
    if (action.id == "org.freedesktop.systemd1.manage-units" &&
        action.lookup("unit") == "$UNIT" &&
        subject.user == "$OPER" &&
        subject.local && subject.active) {
        var verb = action.lookup("verb");
        if (verb == "start" || verb == "stop" || verb == "restart") {
            return polkit.Result.YES;
        }
    }
});
EOF
        chmod 0644 "$RULE"
    fi
    say "  $OPER may start, stop and restart $UNIT"
    DONE+=("polkit rule $RULE: $OPER may start, stop and restart $UNIT only")
fi
echo

# ---- 3. the journal -------------------------------------------------------
echo "--- 3. group systemd-journal -----------------------------------------"
if id -nG "$OPER" | tr ' ' '\n' | grep -qx systemd-journal; then
    say "  $OPER is already in systemd-journal"
else
    if [ "$DRY_RUN" = "1" ]; then
        say "    [dry-run] would run: usermod -aG systemd-journal $OPER"
    else
        usermod -aG systemd-journal "$OPER"
    fi
    say "  added $OPER to systemd-journal; it takes effect at the next login"
    DONE+=("added $OPER to systemd-journal (log out and in again)")
fi
echo

# ---- 4. the site's agent, read only ---------------------------------------
# The panel's "Удалённое управление" is on only when the agent's target is this
# unit. Only the target is read; the config's token is never printed.
echo "--- 4. the site's agent (read only) ----------------------------------"
for agent in chirp-agent.service chirp-live.service; do
    config=$(systemctl show -p Environment "$agent" 2>/dev/null \
             | tr ' ' '\n' | sed -n 's/^\(Environment=\)\{0,1\}AGENT_CONFIG=//p' | head -1)
    if [ -z "$config" ]; then
        say "  $agent: no AGENT_CONFIG"
        continue
    fi
    target=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("target", ""))' \
             "$config" 2>/dev/null)
    if [ "$target" = "$UNIT" ] || [ "$target" = "${UNIT%.service}" ]; then
        say "  $agent: $config targets $UNIT"
    else
        say "  *** $agent: $config targets '${target:-nothing}', not $UNIT;"
        say "  *** set \"target\": \"$UNIT\" there for the site to drive the sounder"
    fi
done
echo

echo "--- done -------------------------------------------------------------"
if [ "${#DONE[@]}" -eq 0 ]; then
    say "  nothing changed"
fi
for line in "${DONE[@]}"; do
    say "  $line"
done
[ "$DRY_RUN" = "1" ] && say "  (dry run: nothing was written)"
say "  The console's START now starts $UNIT; it is not started here."
