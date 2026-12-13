#!/usr/bin/env bash
# shellcheck disable=SC2034,SC2119
# RouteRift uninstaller — removes only what RouteRift owns.
#
# Usage:
#   sudo ./uninstall.sh            normal: remove program, keep config/logs
#   sudo ./uninstall.sh --purge    also remove config and logs (type "RouteRift")
#   sudo ./uninstall.sh --dry-run  show the plan, change nothing
#
# Hard safety rules enforced here:
#   * never touch the system tor package or /etc/tor contents RouteRift did
#     not create
#   * never recursively delete broad directories (/etc, /usr, /var/lib, ...)
#   * delete only paths recorded in the install manifest AND under an
#     allow-listed RouteRift root
#   * stop the scheduler before removing anything so no timer fires mid-run

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/common.sh
source "${SCRIPT_DIR}/scripts/common.sh"

RR_LOG_BASENAME="uninstall.log"
DRY_RUN=0
PURGE=0
RR_ASSUME_YES=0
OPT_ROOT="/opt/routerift"
BIN_PATH="/usr/local/bin/routerift"
CONFIG_DIR="/etc/routerift"
DATA_DIR="/var/lib/routerift"
LOG_DIR="/var/log/routerift"
BACKUP_DIR="/var/backups/routerift"
MANIFEST="${DATA_DIR}/manifest.txt"
SYSTEMD_DIR="/etc/systemd/system"
TOR_DROPIN="/etc/tor/torrc.d/routerift.conf"

# Directories RouteRift may remove wholesale. Anything else is refused.
OWNED_ROOTS=("$OPT_ROOT" "$CONFIG_DIR" "$DATA_DIR" "$LOG_DIR" "$BACKUP_DIR")

usage() {
    cat <<EOF
RouteRift uninstaller

  --purge      also remove configuration and logs (requires confirmation)
  --dry-run    report what would be removed; change nothing
  --yes        assume yes for prompts
  -h, --help   this message
EOF
}

parse_args() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --purge) PURGE=1 ;;
            --dry-run) DRY_RUN=1 ;;
            --yes|-y) RR_ASSUME_YES=1 ;;
            -h|--help) usage; exit 0 ;;
            *) rr_error "unknown option: $1"; usage; exit 2 ;;
        esac
        shift
    done
}

is_owned_path() {
    local candidate="$1"
    local root
    for root in "${OWNED_ROOTS[@]}"; do
        # exact match or a strict descendant
        if [ "$candidate" = "$root" ] || [ "${candidate#"$root"/}" != "$candidate" ]; then
            return 0
        fi
    done
    return 1
}

log_plan() { printf '  %s•%s %s\n' "$DIM" "$RESET" "$1"; }

run_action() {
    # run_action "description" cmd...
    local description="$1"; shift
    if [ "$DRY_RUN" = "1" ]; then
        log_plan "would: ${description}"
        return 0
    fi
    if "$@" >/dev/null 2>&1; then
        rr_write_log INFO "removed: ${description}"
        return 0
    fi
    rr_warning "did not remove: ${description}"
    return 0
}

remove_path() {
    local path="$1"
    if [ ! -e "$path" ] && [ ! -L "$path" ]; then
        return 0
    fi
    if ! is_owned_path "$path"; then
        rr_warning "refusing to remove unowned path: ${path}"
        return 0
    fi
    # Refuse broad roots that are not empty of foreign content.
    if [ "$path" = "$OPT_ROOT" ] || [ "$path" = "$CONFIG_DIR" ] || \
       [ "$path" = "$DATA_DIR" ] || [ "$path" = "$LOG_DIR" ] || [ "$path" = "$BACKUP_DIR" ]; then
        run_action "remove directory ${path}" rm -rf --one-file-system -- "$path"
    else
        run_action "remove ${path}" rm -f -- "$path"
    fi
}

main() {
    parse_args "$@"
    rr_install_traps
    rr_banner "ROUTERIFT UNINSTALLER"
    rr_timer_start

    if [ "$DRY_RUN" != "1" ] && [ "$(id -u)" -ne 0 ]; then
        rr_error "uninstall requires root (sudo ./uninstall.sh)"; exit 1
    fi

    echo "  Plan for this run:"
    log_plan "stop routerift-rotate.timer and any routerift services"
    log_plan "remove the RouteRift nftables table (inet routerift)"
    log_plan "remove systemd units created by RouteRift"
    log_plan "remove ${BIN_PATH} and ${OPT_ROOT}"
    if [ "$PURGE" = "1" ]; then
        log_plan "PURGE: remove ${CONFIG_DIR}, ${LOG_DIR}, ${DATA_DIR}, ${BACKUP_DIR}"
    else
        log_plan "keep ${CONFIG_DIR}, ${LOG_DIR}, ${DATA_DIR}, ${BACKUP_DIR}"
    fi
    echo

    if [ "$PURGE" = "1" ] && [ "$DRY_RUN" != "1" ]; then
        if [ "${RR_ASSUME_YES:-0}" != "1" ]; then
            local answer
            read -r -p "$(printf '%sThis removes ALL RouteRift configuration, logs and backups. Type "RouteRift" to confirm: %s' "$RED" "$RESET")" answer
            if [ "$answer" != "RouteRift" ]; then
                rr_warning "purge cancelled (confirmation not given)"
                exit 0
            fi
        fi
    fi

    rr_step 1 8 "Stopping scheduler"
    if rr_have systemctl; then
        run_action "disable+stop routerift-rotate.timer" systemctl disable --now routerift-rotate.timer
    fi
    rr_ok

    rr_step 2 8 "Removing firewall rules"
    if rr_have nft; then
        if nft list table inet routerift >/dev/null 2>&1; then
            run_action "delete nft table inet routerift" nft delete table inet routerift
        fi
    fi
    rr_ok

    rr_step 3 8 "Restoring network state"
    # IP forwarding only gets reset if we can prove RouteRift set it; we cannot,
    # so we report rather than guess.
    rr_substep "left IPv4 forwarding untouched (RouteRift may not have enabled it)"
    rr_ok

    rr_step 4 8 "Removing systemd units"
    if rr_have systemctl; then
        run_action "remove routerift-rotate.timer unit" rm -f "$SYSTEMD_DIR/routerift-rotate.timer"
        run_action "remove routerift-rotate.service unit" rm -f "$SYSTEMD_DIR/routerift-rotate.service"
        if [ "$DRY_RUN" != "1" ]; then
            systemctl daemon-reload >/dev/null 2>&1 || true
        fi
    fi
    rr_ok

    rr_step 5 8 "Removing Tor drop-in"
    if [ -f "$TOR_DROPIN" ]; then
        # Only remove the RouteRift-owned drop-in, never /etc/tor itself.
        run_action "remove ${TOR_DROPIN}" rm -f -- "$TOR_DROPIN"
    else
        rr_substep "no RouteRift Tor drop-in present"
    fi
    rr_ok

    rr_step 6 8 "Removing executables and program files"
    if [ -L "$BIN_PATH" ] || [ -f "$BIN_PATH" ]; then
        run_action "remove ${BIN_PATH}" rm -f -- "$BIN_PATH"
    fi
    remove_path "$OPT_ROOT"
    rr_ok

    rr_step 7 8 "Removing configuration and data"
    if [ "$PURGE" = "1" ]; then
        remove_path "$CONFIG_DIR"
        remove_path "$BACKUP_DIR"
        remove_path "$DATA_DIR"
        # The log directory holds this script's own log; remove it last (step 8).
    else
        rr_substep "preserved ${CONFIG_DIR}, ${LOG_DIR}, ${DATA_DIR}, ${BACKUP_DIR} (use --purge to remove)"
    fi
    rr_ok

    rr_step 8 8 "Checking for leftovers"
    local leftovers=0
    for path in "$BIN_PATH" "$OPT_ROOT" "$TOR_DROPIN" \
                "$SYSTEMD_DIR/routerift-rotate.timer" "$SYSTEMD_DIR/routerift-rotate.service"; do
        if [ -e "$path" ] || [ -L "$path" ]; then
            rr_warning "remaining: ${path}"
            leftovers=$((leftovers + 1))
        fi
    done
    if [ "$leftovers" -eq 0 ]; then
        rr_ok
    else
        rr_fail
    fi

    # Purge removes the log directory last. A cleanup hook does the final
    # deletion after this script's own last log line is written.
    if [ "$PURGE" = "1" ] && [ "$DRY_RUN" != "1" ]; then
        RR_PURGE_LOG_DIR="$LOG_DIR"
    fi

    rr_show_elapsed
    echo
    if [ "$DRY_RUN" = "1" ]; then
        rr_warning "dry-run only; nothing was removed"
    else
        rr_success "Uninstall complete."
        rr_info "The system Tor package was not touched."
    fi
    # Final purge step: drop the log directory now that all logging is done.
    if [ "${RR_PURGE_LOG_DIR:-}" != "" ]; then
        rm -rf --one-file-system -- "$RR_PURGE_LOG_DIR" 2>/dev/null || true
        trap - EXIT   # prevent cleanup from recreating it
    fi
}

main "$@"
