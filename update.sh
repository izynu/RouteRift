#!/usr/bin/env bash
# shellcheck disable=SC2034,SC2119
# RouteRift updater — check, back up, stage, validate, switch, roll back.
#
# Usage:
#   sudo ./update.sh             interactive update (shows the plan, asks)
#   sudo ./update.sh --check     report only; never changes anything
#   sudo ./update.sh --yes       non-interactive update
#   sudo ./update.sh --rollback  restore the most recent backup
#
# The updater never git-resets, never cleans untracked files, and never
# overwrites user configuration. If the new build fails validation, the
# previous installation is restored automatically.

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/common.sh
source "${SCRIPT_DIR}/scripts/common.sh"

RR_LOG_BASENAME="update.log"
RR_ASSUME_YES=0
CHECK_ONLY=0
ROLLBACK=0
OPT_ROOT="/opt/routerift"
BIN_PATH="/usr/local/bin/routerift"
CONFIG_DIR="/etc/routerift"
BACKUP_DIR="/var/backups/routerift"
REPO_API="https://api.github.com/repos/izynu/RouteRift"
TOTAL_STEPS=7

usage() {
    cat <<EOF
RouteRift updater

  --check       only check for an update
  --yes         apply without prompting
  --rollback    restore the most recent backup
  -h, --help    this message
EOF
}

parse_args() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --check) CHECK_ONLY=1 ;;
            --yes|-y) RR_ASSUME_YES=1 ;;
            --rollback) ROLLBACK=1 ;;
            -h|--help) usage; exit 0 ;;
            *) rr_error "unknown option: $1"; usage; exit 2 ;;
        esac
        shift
    done
}

current_version() {
    if [ -x "$BIN_PATH" ]; then
        "$BIN_PATH" --version 2>/dev/null | awk '{print $2}' | head -1
    else
        echo "0.0.0"
    fi
}

remote_version() {
    local json
    if ! rr_have curl; then
        echo ""
        return 0
    fi
    json=$(curl -fsSL --max-time 15 "${REPO_API}/releases/latest" 2>/dev/null) || { echo ""; return 0; }
    printf '%s' "$json" | grep -o '"tag_name"[[:space:]]*:[[:space:]]*"[^"]*"' \
        | head -1 | sed -E 's/.*"([^"]*)"$/\1/' | sed 's/^v//'
}

version_gt() {
    # returns 0 if $1 > $2 (semver-ish, numeric compare)
    [ "$1" != "$2" ] || return 1
    local IFS=.
    # shellcheck disable=SC2206
    local -a a=($1) b=($2)
    local i
    for i in 0 1 2; do
        local x="${a[$i]:-0}" y="${b[$i]:-0}"
        x="${x%%[!0-9]*}"; y="${y%%[!0-9]*}"
        x="${x:-0}"; y="${y:-0}"
        if [ "$x" -gt "$y" ]; then return 0; fi
        if [ "$x" -lt "$y" ]; then return 1; fi
    done
    return 1
}

do_rollback() {
    rr_banner "ROUTERIFT ROLLBACK"
    rr_timer_start
    local latest
    latest=$(find "${BACKUP_DIR}" -maxdepth 1 -name 'routerift.*.bak' -printf '%T@ %p\n' 2>/dev/null \
        | sort -rn | head -1 | awk '{print $2}')
    if [ -z "$latest" ]; then
        rr_error "no backup found in ${BACKUP_DIR}"
        exit 1
    fi
    if [ ! -x "$latest" ] && [ ! -f "$latest" ]; then
        rr_error "backup ${latest} is not a file"
        exit 1
    fi
    rr_step 1 3 "Restoring ${latest}"
    if ! "$latest" --version >/dev/null 2>&1; then
        rr_fail; rr_error "backup failed its own version check"; exit 1
    fi
    install -m 0755 "$latest" "$BIN_PATH"
    rr_ok
    rr_step 2 3 "Recording rollback"
    rr_write_log INFO "rollback to ${latest}"
    rr_ok
    rr_step 3 3 "Verifying"
    if "$BIN_PATH" --version >/dev/null 2>&1; then
        rr_ok
    else
        rr_fail
        exit 1
    fi
    rr_show_elapsed
    rr_success "Rolled back to $(current_version)"
}

main() {
    parse_args "$@"
    rr_install_traps
    if [ "$ROLLBACK" = "1" ]; then
        do_rollback
        exit 0
    fi

    rr_banner "ROUTERIFT UPDATER"
    rr_timer_start

    local old new
    rr_step 1 "$TOTAL_STEPS" "Checking current version"
    old="$(current_version)"
    if [ -z "$old" ]; then
        rr_fail; rr_error "RouteRift is not installed (${BIN_PATH} missing)"; exit 1
    fi
    rr_ok; rr_substep "installed: ${old}"

    rr_step 2 "$TOTAL_STEPS" "Fetching remote version"
    new="$(remote_version)"
    if [ -z "$new" ]; then
        rr_warnline
        rr_warning "could not reach GitHub; treating this repo checkout as the update source"
        new="$old"
    else
        rr_ok; rr_substep "remote: ${new}"
    fi

    rr_step 3 "$TOTAL_STEPS" "Comparing versions"
    if [ "$CHECK_ONLY" = "1" ]; then
        rr_ok
        if version_gt "$new" "$old"; then
            rr_info "update available: ${old} -> ${new}"
        else
            rr_info "already up to date (${old})"
        fi
        exit 0
    fi
    rr_ok

    if ! rr_confirm "Update ${old} -> ${new} from ${SCRIPT_DIR}?"; then
        rr_warning "update cancelled"
        exit 0
    fi

    rr_step 4 "$TOTAL_STEPS" "Backing up current installation"
    if [ "$(id -u)" -ne 0 ]; then
        rr_fail; rr_error "updating requires root"; exit 1
    fi
    mkdir -p "$BACKUP_DIR"
    if [ -x "$BIN_PATH" ] || [ -f "$BIN_PATH" ]; then
        local backup
        backup="${BACKUP_DIR}/routerift.$(date -u +%Y%m%dT%H%M%SZ).bak"
        cp -p "$BIN_PATH" "$backup"
        rr_ok; rr_substep "backed up to ${backup}"
    else
        rr_warnline; rr_warning "no existing binary to back up"
    fi

    rr_step 5 "$TOTAL_STEPS" "Installing update"
    # A venv hard-codes its own absolute path in every console-script shebang,
    # so it cannot be built elsewhere and moved. Instead: move the old install
    # aside, build the new venv at the final path, and roll back by moving the
    # old tree back if anything fails.
    local old_tree="${OPT_ROOT}.old"
    rm -rf -- "$old_tree"
    if [ -d "$OPT_ROOT" ]; then
        mv "$OPT_ROOT" "$old_tree"
    fi
    if ! python3 -m venv "${OPT_ROOT}/venv" >/dev/null 2>&1; then
        rr_fail; rr_error "failed to create venv"
        [ -d "$old_tree" ] && mv "$old_tree" "$OPT_ROOT"
        exit 1
    fi
    if ! "${OPT_ROOT}/venv/bin/pip" install --quiet "${SCRIPT_DIR}" >/dev/null 2>&1; then
        rr_fail; rr_error "pip install failed; restoring previous install"
        rm -rf -- "$OPT_ROOT"
        [ -d "$old_tree" ] && mv "$old_tree" "$OPT_ROOT"
        ln -sfn "${OPT_ROOT}/venv/bin/routerift" "$BIN_PATH"
        exit 1
    fi
    rr_ok; rr_substep "built at ${OPT_ROOT}"

    rr_step 6 "$TOTAL_STEPS" "Running health checks"
    if ! "${OPT_ROOT}/venv/bin/routerift" --version >/dev/null 2>&1; then
        rr_fail; rr_error "new build failed its version check; restoring previous install"
        rm -rf -- "$OPT_ROOT"
        [ -d "$old_tree" ] && mv "$old_tree" "$OPT_ROOT"
        ln -sfn "${OPT_ROOT}/venv/bin/routerift" "$BIN_PATH"
        exit 1
    fi
    rr_ok; rr_substep "build runs: $("${OPT_ROOT}/venv/bin/routerift" --version | head -1)"

    rr_step 7 "$TOTAL_STEPS" "Finalizing"
    ln -sfn "${OPT_ROOT}/venv/bin/routerift" "$BIN_PATH"
    if ! "$BIN_PATH" --version >/dev/null 2>&1; then
        rr_fail; rr_error "post-activation check failed; rolling back"
        rm -rf -- "$OPT_ROOT"
        [ -d "$old_tree" ] && mv "$old_tree" "$OPT_ROOT"
        ln -sfn "${OPT_ROOT}/venv/bin/routerift" "$BIN_PATH"
        exit 1
    fi
    rm -rf -- "$old_tree"
    rr_ok

    rr_show_elapsed
    echo
    rr_success "Update completed successfully."
    printf '  %sPrevious Version%s : %s\n' "$DIM" "$RESET" "$old"
    printf '  %sCurrent Version%s  : %s\n' "$DIM" "$RESET" "$(current_version)"
    echo
}

main "$@"
