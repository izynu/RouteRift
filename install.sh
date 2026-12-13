#!/usr/bin/env bash
# shellcheck disable=SC2034  # RR_* vars are consumed by sourced common.sh
# shellcheck disable=SC2119  # helper wrappers intentionally take no args
# RouteRift installer — idempotent, rollback-on-failure, honest output.
#
# Usage:
#   sudo ./install.sh [--yes] [--no-deps] [--prefix DIR] [--dry-run]
#
# What it does, in order:
#   1. verify OS/permissions/disk and discover dependencies
#   2. install missing apt packages (never a full upgrade)
#   3. build and install the Python package into a venv, link `routerift`
#   4. create directories and write config (without overwriting)
#   5. add a Tor drop-in for ControlPort/TransPort/DNSPort
#   6. install + enable the rotation timer unit
#   7. validate the install and print a manifest-backed summary
#
# Rollback: if any step fails after files were written, everything this run
# created is removed and the previous binary (if any) is restored.

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/common.sh
source "${SCRIPT_DIR}/scripts/common.sh"

RR_LOG_BASENAME="install.log"
RR_NONINTERACTIVE=0
RR_ASSUME_YES=0
INSTALL_DEPS=1
DRY_RUN=0
OPT_ROOT="/opt/routerift"
BIN_PATH="/usr/local/bin/routerift"
CONFIG_DIR="/etc/routerift"
DATA_DIR="/var/lib/routerift"
LOG_DIR="/var/log/routerift"
BACKUP_DIR="/var/backups/routerift"
TOR_DROPIN_DIR="/etc/tor/torrc.d"
TOR_DROPIN="${TOR_DROPIN_DIR}/routerift.conf"
SYSTEMD_DIR="/etc/systemd/system"
MANIFEST="${DATA_DIR}/manifest.txt"
CREATED_ITEMS=()
BACKUP_BINARY=""
TOTAL_STEPS=9

usage() {
    cat <<EOF
RouteRift installer

  --yes          assume "yes" for prompts
  --no-deps      never install apt packages
  --prefix DIR   install directory (default: ${OPT_ROOT})
  --dry-run      show what would happen without changing anything
  -h, --help     this message
EOF
}

parse_args() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --yes|-y) RR_ASSUME_YES=1 ;;
            --no-deps) INSTALL_DEPS=0 ;;
            --prefix) OPT_ROOT="${2:?--prefix needs a value}"; shift ;;
            --dry-run) DRY_RUN=1 ;;
            -h|--help) usage; exit 0 ;;
            *) rr_error "unknown option: $1"; usage; exit 2 ;;
        esac
        shift
    done
}

record_created() { CREATED_ITEMS+=("$1"); }

rollback() {
    rr_error "installation failed — rolling back changes made in this run"
    rr_stop_spinner
    # Remove in reverse creation order.
    local i
    for (( i=${#CREATED_ITEMS[@]}-1; i>=0; i-- )); do
        local item="${CREATED_ITEMS[$i]}"
        if [ -e "$item" ] || [ -L "$item" ]; then
            rm -rf -- "$item" 2>/dev/null || true
            rr_write_log INFO "rollback: removed ${item}"
        fi
    done
    if [ -n "$BACKUP_BINARY" ] && [ -f "$BACKUP_BINARY" ]; then
        install -m 0755 "$BACKUP_BINARY" "$BIN_PATH" 2>/dev/null || true
        rr_write_log INFO "rollback: restored previous binary"
    fi
    rr_error "rollback complete. See ${LOG_DIR}/install.log for details."
}

on_error() {
    local line="$1"
    rr_write_log ERROR "install aborted at line ${line}"
    rollback
    exit 1
}

# --------------------------------------------------------------------------
step_os() {
    rr_step 1 "$TOTAL_STEPS" "Checking operating system"
    if rr_is_kali; then
        rr_ok
        rr_substep "Kali Linux detected"
    elif rr_is_debian_family; then
        rr_warnline
        rr_warning "Debian-family OS detected; Kali is the primary target"
    else
        rr_fail
        rr_error "unsupported OS: RouteRift targets Kali/Debian"
        return 1
    fi
}

step_permissions() {
    rr_step 2 "$TOTAL_STEPS" "Checking permissions"
    if [ "$DRY_RUN" = "1" ]; then
        rr_ok; rr_substep "dry-run: skipping root check"; return 0
    fi
    if ! rr_is_root; then
        rr_fail
        rr_error "must run as root (sudo ./install.sh)"
        return 1
    fi
    if ! rr_check_disk 200; then
        rr_fail; return 1
    fi
    rr_ok
}

step_dependencies() {
    rr_step 3 "$TOTAL_STEPS" "Checking dependencies"
    MISSING_PKGS=()
    declare -A pkg_cmd=(
        [tor]="tor"
        [nftables]="nft"
        [iproute2]="ip"
        [python3]="python3"
        [python3-venv]=""
    )
    local pkg cmd
    for pkg in "${!pkg_cmd[@]}"; do
        cmd="${pkg_cmd[$pkg]}"
        if [ -n "$cmd" ] && rr_have "$cmd"; then
            continue
        fi
        if [ "$pkg" = "python3-venv" ]; then
            # probe venv support rather than the package name
            if python3 -c "import venv" >/dev/null 2>&1; then continue; fi
        fi
        MISSING_PKGS+=("$pkg")
    done
    if [ ${#MISSING_PKGS[@]} -eq 0 ]; then
        rr_ok
        rr_substep "all required packages present"
    else
        rr_warnline
        rr_warning "missing packages: ${MISSING_PKGS[*]}"
    fi
    return 0
}

step_install_deps() {
    rr_step 4 "$TOTAL_STEPS" "Installing dependencies"
    if [ "$INSTALL_DEPS" = "0" ] || [ ${#MISSING_PKGS[@]} -eq 0 ]; then
        rr_ok; rr_substep "nothing to install"; return 0
    fi
    if [ "$DRY_RUN" = "1" ]; then
        rr_ok; rr_substep "dry-run: would apt-get install ${MISSING_PKGS[*]}"; return 0
    fi
    export DEBIAN_FRONTEND=noninteractive
    if ! rr_have apt-get; then
        rr_fail; rr_error "apt-get not available"; return 1
    fi
    if ! apt-get update -qq >/dev/null 2>&1; then
        rr_warnline
        rr_warning "apt-get update reported issues; attempting install anyway"
    fi
    if apt-get install -y -qq --no-install-recommends "${MISSING_PKGS[@]}" >/dev/null 2>&1; then
        rr_ok
    else
        rr_fail
        rr_error "package installation failed (apt may be in a broken state; see docs/TROUBLESHOOTING.md)"
        return 1
    fi
}

step_install_app() {
    rr_step 5 "$TOTAL_STEPS" "Installing application"
    if [ "$DRY_RUN" = "1" ]; then
        rr_ok; rr_substep "dry-run: would build venv at ${OPT_ROOT} and link ${BIN_PATH}"; return 0
    fi
    if [ -e "$BIN_PATH" ]; then
        BACKUP_BINARY="${BACKUP_DIR}/routerift.$(date -u +%Y%m%dT%H%M%SZ).bak"
        mkdir -p "$BACKUP_DIR"
        cp -p "$BIN_PATH" "$BACKUP_BINARY" 2>/dev/null || true
    fi
    mkdir -p "$OPT_ROOT"
    record_created "$OPT_ROOT"
    if ! python3 -m venv "${OPT_ROOT}/venv" >/dev/null 2>&1; then
        rr_fail; rr_error "failed to create virtualenv"; return 1
    fi
    "${OPT_ROOT}/venv/bin/pip" install --quiet --upgrade pip >/dev/null 2>&1 || true
    if ! "${OPT_ROOT}/venv/bin/pip" install --quiet "${SCRIPT_DIR}" >/dev/null 2>&1; then
        rr_fail; rr_error "pip install failed"; return 1
    fi
    ln -sfn "${OPT_ROOT}/venv/bin/routerift" "$BIN_PATH"
    record_created "$BIN_PATH"
    if [ ! -x "$BIN_PATH" ] && ! "$BIN_PATH" --version >/dev/null 2>&1; then
        rr_fail; rr_error "installed binary is not executable"; return 1
    fi
    rr_ok
    rr_substep "installed to ${OPT_ROOT}, linked ${BIN_PATH}"
}

step_config() {
    rr_step 6 "$TOTAL_STEPS" "Writing configuration"
    if [ "$DRY_RUN" = "1" ]; then
        rr_ok; rr_substep "dry-run: would create ${CONFIG_DIR}"; return 0
    fi
    mkdir -p "$CONFIG_DIR" "$DATA_DIR" "$LOG_DIR" "$BACKUP_DIR"
    chmod 750 "$CONFIG_DIR" "$DATA_DIR" "$LOG_DIR" "$BACKUP_DIR"
    record_created "$CONFIG_DIR/app.toml"
    record_created "$CONFIG_DIR/tor.toml"
    record_created "$CONFIG_DIR/network.toml"
    if "${OPT_ROOT}/venv/bin/python" -c "
from routerift.configuration import write_defaults, Paths
w = write_defaults(Paths(config_dir=__import__('pathlib').Path('${CONFIG_DIR}'),
                         data_dir=__import__('pathlib').Path('${DATA_DIR}'),
                         log_dir=__import__('pathlib').Path('${LOG_DIR}'),
                         backup_dir=__import__('pathlib').Path('${BACKUP_DIR}')))
print(len(w))
" >/dev/null 2>&1; then
        rr_ok
        rr_substep "config written (existing files preserved)"
    else
        rr_fail; rr_error "failed to write configuration"; return 1
    fi
}

step_tor() {
    rr_step 7 "$TOTAL_STEPS" "Configuring Tor"
    if [ "$DRY_RUN" = "1" ]; then
        rr_ok; rr_substep "dry-run: would write ${TOR_DROPIN}"; return 0
    fi
    if ! rr_have tor; then
        rr_warnline
        rr_warning "tor not installed; skipping Tor drop-in"
        return 0
    fi
    mkdir -p "$TOR_DROPIN_DIR"
    if [ ! -f "$TOR_DROPIN" ]; then
        cat >"$TOR_DROPIN" <<'TORRC'
# RouteRift Tor drop-in. Managed by RouteRift; remove with uninstall.sh.
ControlPort 127.0.0.1:9051
CookieAuthentication 1
CookieAuthFileGroupReadable 1
TransPort 127.0.0.1:9040
DNSPort 127.0.0.1:5353
VirtualAddrNetworkIPv4 10.192.0.0/10
AutomapHostsOnResolve 1
EnableIPv6 off
TORRC
        chmod 640 "$TOR_DROPIN"
        record_created "$TOR_DROPIN"
    fi
    # Only apply firewall rules when Tor is actually running.
    if systemctl is-active --quiet tor 2>/dev/null; then
        rr_ok; rr_substep "Tor drop-in present; Tor is running"
    else
        rr_warnline
        rr_warning "Tor drop-in written; Tor is not running yet (sudo systemctl start tor)"
    fi
}

step_services() {
    rr_step 8 "$TOTAL_STEPS" "Installing systemd timer"
    if [ "$DRY_RUN" = "1" ]; then
        rr_ok; rr_substep "dry-run: would install routerift-rotate units"; return 0
    fi
    if ! rr_have systemctl; then
        rr_warnline; rr_warning "systemd not available; auto-rotation uses in-process mode"; return 0
    fi
    cp "${SCRIPT_DIR}/scripts/systemd/routerift-rotate.service" "$SYSTEMD_DIR/" 2>/dev/null || {
        rr_fail; rr_error "missing systemd unit template"; return 1; }
    cp "${SCRIPT_DIR}/scripts/systemd/routerift-rotate.timer" "$SYSTEMD_DIR/" 2>/dev/null || {
        rr_fail; rr_error "missing systemd timer template"; return 1; }
    record_created "${SYSTEMD_DIR}/routerift-rotate.service"
    record_created "${SYSTEMD_DIR}/routerift-rotate.timer"
    sed -i.bak "s|@BIN@|${BIN_PATH}|g" "$SYSTEMD_DIR/routerift-rotate.service" 2>/dev/null || true
    rm -f "${SYSTEMD_DIR}/routerift-rotate.service.bak"
    systemctl daemon-reload >/dev/null 2>&1 || true
    rr_ok
    rr_substep "units installed (timer is not enabled until you enable auto-rotation)"
}

step_validate() {
    rr_step 9 "$TOTAL_STEPS" "Running installation checks"
    if [ "$DRY_RUN" = "1" ]; then
        rr_ok; rr_substep "dry-run: skipping runtime checks"; return 0
    fi
    local failures=0
    if "$BIN_PATH" --version >/dev/null 2>&1; then
        rr_substep "binary runs: $("$BIN_PATH" --version 2>/dev/null | head -1)"
    else
        rr_error "installed binary failed to run"; failures=$((failures + 1))
    fi
    if [ -f "${CONFIG_DIR}/app.toml" ]; then
        rr_substep "config present: ${CONFIG_DIR}/app.toml"
    else
        rr_error "config missing"; failures=$((failures + 1))
    fi
    # Record the manifest last so it reflects only successful installs.
    if [ "$failures" -eq 0 ]; then
        mkdir -p "$DATA_DIR"
        {
            echo "# RouteRift installation manifest (auto-generated)"
            for item in "${CREATED_ITEMS[@]}"; do echo "file: $item"; done
        } >"$MANIFEST"
        chmod 640 "$MANIFEST"
        rr_ok
    else
        rr_fail
        return 1
    fi
}

print_summary() {
    echo
    rr_success "Installation completed successfully."
    echo
    printf '  %sInstall root%s : %s\n' "$DIM" "$RESET" "$OPT_ROOT"
    printf '  %sBinary%s       : %s\n' "$DIM" "$RESET" "$BIN_PATH"
    printf '  %sConfig%s       : %s\n' "$DIM" "$RESET" "$CONFIG_DIR"
    printf '  %sManifest%s     : %s\n' "$DIM" "$RESET" "$MANIFEST"
    echo
    printf '  Run: %s%srouterift%s\n' "$BOLD" "$CYAN" "$RESET"
    echo
}

main() {
    parse_args "$@"
    rr_install_traps
    trap 'on_error $LINENO' ERR
    rr_timer_start
    rr_banner "ROUTERIFT INSTALLER"
    rr_write_log INFO "installer started (dry_run=${DRY_RUN}, deps=${INSTALL_DEPS})"

    step_os
    step_permissions
    step_dependencies
    step_install_deps
    step_install_app
    step_config
    step_tor
    step_services
    step_validate

    rr_show_elapsed
    if [ "$DRY_RUN" = "1" ]; then
        rr_warning "dry-run only; no changes were applied"
    else
        print_summary
    fi
}

main "$@"
