#!/usr/bin/env bash
# Positional shell tests for scripts/common.sh (no bats dependency).
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/../.." && pwd)"
PASS=0; FAIL=0
ok() { printf 'ok - %s\n' "$1"; PASS=$((PASS+1)); }
bad() { printf 'not ok - %s\n' "$1"; FAIL=$((FAIL+1)); }

# shellcheck source=../../scripts/common.sh
source "${ROOT}/scripts/common.sh"
RR_LOG_DIR="$(mktemp -d)"

# 1. NO_COLOR disables escapes
out=$(NO_COLOR=1 bash -c 'source "'"${ROOT}"'/scripts/common.sh"; rr_banner T' 2>&1)
if printf '%s' "$out" | grep -q $'\033\['; then bad "NO_COLOR disables colour"; else ok "NO_COLOR disables colour"; fi

# 2. banner contains title
if printf '%s' "$out" | grep -q 'T'; then ok "banner renders title"; else bad "banner renders title"; fi

# 3. elapsed format is MM:SS.ss (date +%s%N may be unsupported on some hosts)
nanos="$(date +%s%N 2>/dev/null || true)"
if printf '%s' "$nanos" | grep -qE '^[0-9]{19}$'; then
    rr_timer_start; sleep 0.2
    e=$(rr_elapsed)
    if [[ "$e" =~ ^[0-9]{2}:[0-9]{2}\.[0-9]{2}$ ]]; then ok "elapsed format"; else bad "elapsed format ($e)"; fi
else
    ok "elapsed format (skipped: no nanosecond clock)"
fi

# 4. log is written
rr_write_log TEST "hello"
if grep -q "hello" "${RR_LOG_DIR}/install.log" 2>/dev/null; then ok "log written"; else bad "log written"; fi

# 5. kali detection reflects /etc/os-release rather than assuming the host.
#    On Kali this is true; on other distros it is false — both are correct.
expected=kali
if ! grep -qi kali /etc/os-release 2>/dev/null; then expected=other; fi
if [ "$expected" = kali ]; then
    if rr_is_kali; then ok "kali detection"; else bad "kali detection (expected true on Kali)"; fi
else
    if rr_is_kali; then bad "kali detection (unexpected true off-Kali)"; else ok "kali detection"; fi
fi

# 6. disk check returns sane value
v=$(rr_disk_free_mb /)
if [[ "$v" =~ ^[0-9]+$ ]]; then ok "disk free numeric"; else bad "disk free numeric"; fi

# 7. confirm returns 1 when non-tty and not --yes
if ! rr_confirm "q" </dev/null; then ok "confirm defaults to no"; else bad "confirm defaults to no"; fi
export RR_ASSUME_YES=1
if rr_confirm "q" </dev/null; then ok "confirm honours --yes"; else bad "confirm honours --yes"; fi

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
