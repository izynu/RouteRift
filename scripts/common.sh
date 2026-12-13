#!/usr/bin/env bash
# RouteRift shared shell library.
# Sourced by install.sh, update.sh and uninstall.sh. Never executed directly.
#
# Provides: coloured output with NO_COLOR/TTY detection, step runners,
# elapsed timers, safe logging, and a cleanup trap that kills background
# spinners. Deliberately no `eval`, no unquoted expansions of untrusted data.

# Guard against double-sourcing
[ -n "${ROUTERIFT_COMMON_LOADED:-}" ] && return 0
ROUTERIFT_COMMON_LOADED=1

set -o pipefail

RR_LOG_DIR="${RR_LOG_DIR:-/var/log/routerift}"
RR_SCRIPT_NAME="$(basename "${BASH_SOURCE[1]:-routerift}")"
rr_log_file() { printf '%s/%s' "$RR_LOG_DIR" "${RR_LOG_BASENAME:-install.log}"; }
RR_START_EPOCH=0
RR_SPINNER_PID=""

# --------------------------------------------------------------------------
# Colour handling
# --------------------------------------------------------------------------
# shellcheck disable=SC2034  # colour vars are consumed by sourcing scripts
rr_setup_colors() {
    if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-dumb}" != "dumb" ] && command -v tput >/dev/null 2>&1; then
        if [ "$(tput colors 2>/dev/null || echo 0)" -ge 8 ]; then
            RED=$'\033[31m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'
            CYAN=$'\033[36m'; MAGENTA=$'\033[35m'; BLUE=$'\033[34m'
            WHITE=$'\033[37m'; DIM=$'\033[2m'; BOLD=$'\033[1m'; RESET=$'\033[0m'
            RR_COLOR=1
            return
        fi
    fi
    RED=""; GREEN=""; YELLOW=""; CYAN=""; MAGENTA=""; BLUE=""
    WHITE=""; DIM=""; BOLD=""; RESET=""
    RR_COLOR=0
}

rr_interactive() { [ -t 1 ] && [ "${RR_NONINTERACTIVE:-0}" != "1" ]; }

# --------------------------------------------------------------------------
# Logging + core messages
# --------------------------------------------------------------------------
rr_ensure_logdir() {
    if [ ! -d "$RR_LOG_DIR" ]; then
        mkdir -p "$RR_LOG_DIR" 2>/dev/null || return 0
    fi
    chmod 750 "$RR_LOG_DIR" 2>/dev/null || true
}

rr_write_log() {
    local level="$1"; shift
    local message="$*"
    rr_ensure_logdir
    local log_file
    log_file="$(rr_log_file)"
    if [ -d "$RR_LOG_DIR" ] && [ -w "$RR_LOG_DIR" ]; then
        printf '%s [%-5s] %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$level" "$message" \
            >>"$log_file" 2>/dev/null || true
    fi
}

rr_banner() {
    local title="${1:-RouteRift}"
    echo
    printf '%s%s╭──────────────────────────────────────────────╮%s\n' "$BOLD" "$CYAN" "$RESET"
    printf '%s%s│%s  %-44s%s%s│%s\n' "$BOLD" "$CYAN" "$RESET" "$title" "$RESET" "$CYAN" "$RESET"
    printf '%s%s╰──────────────────────────────────────────────╯%s\n' "$BOLD" "$CYAN" "$RESET"
    echo
}

rr_step() {
    # rr_step "3" "9" "Installing application"
    local num="$1" total="$2"; shift 2
    local message="$*"
    printf '%s[%02d/%02d]%s %-42s ' "$CYAN" "$num" "$total" "$RESET" "$message"
    rr_write_log INFO "step ${num}/${total}: ${message}"
}

rr_ok()   { printf '%sDONE%s\n' "$GREEN" "$RESET"; rr_write_log INFO "ok: $*"; }
rr_fail() { printf '%sFAILED%s\n' "$RED" "$RESET"; rr_write_log ERROR "$*"; }
rr_warnline() { printf '%sWARN%s\n' "$YELLOW" "$RESET"; }

rr_info()    { printf '%s•%s %s\n' "$BLUE" "$RESET" "$*"; }
rr_success() { printf '%s✓%s %s\n' "$GREEN" "$RESET" "$*"; rr_write_log INFO "success: $*"; }
rr_warning() { printf '%s!%s %s\n' "$YELLOW" "$RESET" "$*"; rr_write_log WARN "warning: $*"; }
rr_error()   { printf '%s✗%s %s\n' "$RED" "$RESET" "$*" >&2; rr_write_log ERROR "error: $*"; }

rr_substep() { printf '  %s→%s %s\n' "$DIM" "$RESET" "$*"; }

# --------------------------------------------------------------------------
# Elapsed timer (seconds.millis)
# --------------------------------------------------------------------------
rr_timer_start() { RR_START_EPOCH=$(date +%s%N); }

rr_elapsed() {
    local now
    now=$(date +%s%N)
    local delta_ms=$(( (now - RR_START_EPOCH) / 1000000 ))
    local secs=$(( delta_ms / 1000 ))
    local millis=$(( delta_ms % 1000 ))
    printf '%02d:%02d.%02d' $((secs / 60)) $((secs % 60)) $((millis / 10))
}

rr_show_elapsed() {
    printf '%sElapsed Time : %s%s\n' "$DIM" "$(rr_elapsed)" "$RESET"
}

# --------------------------------------------------------------------------
# Spinner (guarded; disabled when non-interactive)
# --------------------------------------------------------------------------
rr_start_spinner() {
    local message="${1:-working}"
    if ! rr_interactive; then
        return 0
    fi
    (
        local frames=('⠋' '⠙' '⠹' '⠸' '⠼' '⠴' '⠦' '⠧' '⠇' '⠏')
        local i=0
        while :; do
            printf '\r%s%s%s %s ' "$DIM" "${frames[$((i % 10))]}" "$RESET" "$message"
            i=$((i + 1))
            sleep 0.1
        done
    ) &
    RR_SPINNER_PID=$!
}

rr_stop_spinner() {
    if [ -n "${RR_SPINNER_PID:-}" ]; then
        kill "$RR_SPINNER_PID" 2>/dev/null || true
        wait "$RR_SPINNER_PID" 2>/dev/null || true
        RR_SPINNER_PID=""
        printf '\r\033[K'
    fi
}

# --------------------------------------------------------------------------
# Command runner with honest exit-status propagation
# --------------------------------------------------------------------------
rr_run() {
    # rr_run "description" cmd args...
    local description="$1"; shift
    rr_write_log INFO "run: $description :: $*"
    if rr_interactive; then
        rr_start_spinner "$description"
    fi
    local rc=0
    "$@" >>"${RR_CMD_LOG:-/dev/null}" 2>&1 || rc=$?
    rr_stop_spinner
    if [ $rc -ne 0 ]; then
        rr_write_log ERROR "command failed (rc=$rc): $description"
    fi
    return $rc
}

# --------------------------------------------------------------------------
# Cleanup trap
# --------------------------------------------------------------------------
rr_cleanup() {
    rr_stop_spinner
    rr_write_log INFO "cleanup: ${RR_SCRIPT_NAME} exiting"
}

rr_install_traps() {
    trap 'rr_cleanup' EXIT
    trap 'rr_error "interrupted"; rr_cleanup; exit 130' INT TERM
}

# --------------------------------------------------------------------------
# Privilege and OS helpers
# --------------------------------------------------------------------------
rr_is_root() { [ "$(id -u)" -eq 0 ]; }

rr_require_root() {
    if ! rr_is_root; then
        rr_error "This operation requires root. Re-run with sudo."
        exit 1
    fi
}

rr_is_kali() {
    [ -r /etc/os-release ] || return 1
    # shellcheck disable=SC1091
    . /etc/os-release
    case "${ID:-} ${NAME:-} ${PRETTY_NAME:-}" in
        *[Kk]ali*) return 0 ;;
        *) return 1 ;;
    esac
}

rr_is_debian_family() {
    [ -r /etc/os-release ] || return 1
    # shellcheck disable=SC1091
    . /etc/os-release
    case "${ID:-}:${ID_LIKE:-}" in
        *kali*|*debian*|*ubuntu*) return 0 ;;
        *) return 1 ;;
    esac
}

rr_have() { command -v "$1" >/dev/null 2>&1; }

rr_confirm() {
    # rr_confirm "prompt" -> 0 on yes
    local prompt="$1"
    if [ "${RR_ASSUME_YES:-0}" = "1" ]; then
        return 0
    fi
    if [ ! -t 0 ]; then
        return 1
    fi
    local reply
    read -r -p "$(printf '%s%s%s [y/N] ' "$YELLOW" "$prompt" "$RESET")" reply
    case "$reply" in
        [yY]|[yY][eE][sS]) return 0 ;;
        *) return 1 ;;
    esac
}

rr_disk_free_mb() {
    local path="${1:-/}"
    df -Pm "$path" 2>/dev/null | awk 'NR==2 {print $4}'
}

rr_check_disk() {
    local required_mb="${1:-200}"
    local avail
    avail=$(rr_disk_free_mb /)
    if [ -z "$avail" ]; then
        rr_warning "could not determine free disk space"
        return 0
    fi
    if [ "$avail" -lt "$required_mb" ]; then
        rr_error "insufficient disk space: ${avail}MB free, ${required_mb}MB required"
        return 1
    fi
    rr_substep "${avail}MB free (>= ${required_mb}MB required)"
    return 0
}

rr_setup_colors
