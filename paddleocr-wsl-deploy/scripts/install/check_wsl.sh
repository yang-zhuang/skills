#!/usr/bin/env bash
# Detect WSL installation state on the Windows host.
# Run from Git Bash or any bash that can see wsl.exe on PATH.
#
# Exit codes:
#   0 = WSL installed and at least one distro is registered
#   1 = WSL not installed (wsl.exe not found)
#   2 = WSL installed but no distro registered
#   3 = wsl.exe exists but could not be probed (blocked by policy / WSL disabled)
#   4 = old inbox WSL CLI: --version / -l -v unsupported, use --list instead
#
# Usage:
#   bash check_wsl.sh

set -u

WSL_BIN=""
for candidate in wsl.exe wsl; do
    if command -v "$candidate" >/dev/null 2>&1; then
        WSL_BIN="$candidate"
        break
    fi
done

if [ -z "$WSL_BIN" ]; then
    echo "[RESULT] WSL_NOT_INSTALLED"
    echo "ACTION: run 'wsl --install -d Ubuntu-24.04' in an elevated PowerShell, then reboot."
    exit 1
fi

echo "=== wsl.exe location ==="
command -v "$WSL_BIN"

echo ""
echo "=== wsl --list (works on all WSL versions) ==="
LIST_OUTPUT="$("$WSL_BIN" --list 2>&1 | tr -d '\r')"
echo "$LIST_OUTPUT"

echo ""
echo "=== wsl --version ==="
VERSION_OUTPUT="$("$WSL_BIN" --version 2>&1 | tr -d '\r')"
echo "$VERSION_OUTPUT"

echo ""
echo "=== wsl --status ==="
STATUS_OUTPUT="$("$WSL_BIN" --status 2>&1 | tr -d '\r')"
echo "$STATUS_OUTPUT"

PROBES="$VERSION_OUTPUT$STATUS_OUTPUT$LIST_OUTPUT"

# Execution blocked by policy, command not found, etc. Do NOT report as "no distro".
if printf '%s' "$PROBES" | grep -Eiq 'Permission denied|Access is denied|blocked by|command not found|not recognized'; then
    echo ""
    echo "[RESULT] WSL_UNPROBABLE"
    echo "wsl.exe exists but probes failed (permission/policy error)."
    echo "ACTION: run 'wsl --list' directly in a normal PowerShell (outside any sandbox)."
    exit 3
fi

# Old inbox WSL CLI: --version / -l -v print the usage block because those
# flags are unsupported. --list is the reliable probe on such systems.
if printf '%s' "$VERSION_OUTPUT" | grep -q '用法: wsl.exe\|Usage: wsl.exe'; then
    echo ""
    echo "[RESULT] WSL_LEGACY_CLI"
    echo "Old wsl.exe: --version is unsupported; help text was printed instead."
    echo "Check Windows version with:"
    echo "  (Get-ItemProperty \"HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\").DisplayVersion"
    echo "WSL2 requires Windows 10 2004+ or Windows 11."
    if printf '%s\n' "$LIST_OUTPUT" | grep -qiE '(Ubuntu|Debian|kali|openSUSE|Fedora|Alpine|SUSE|oracle|pengwin)'; then
        echo ""
        echo "[DETAIL] A distro appears in --list output; WSL may be usable despite the old CLI."
        exit 0
    fi
    echo ""
    echo "[DETAIL] No distro detected in --list."
    exit 2
fi

# wsl.exe on PATH but every probe silent -> blocked or WSL feature disabled.
if [ -z "$PROBES" ]; then
    echo ""
    echo "[RESULT] WSL_UNPROBABLE"
    echo "wsl.exe exists but produced no output for any probe."
    echo "Likely causes: blocked by command security policy, or WSL feature disabled."
    echo "ACTION: run 'wsl --list' directly in a normal PowerShell (outside any sandbox),"
    echo "        or enable 'Windows Subsystem for Linux' in Windows features."
    exit 3
fi

# Detect registered distro: look for a known distro name in the --list output.
if printf '%s\n' "$LIST_OUTPUT" | grep -qiE '(Ubuntu|Debian|kali|openSUSE|Fedora|Alpine|SUSE|oracle|pengwin)'; then
    echo ""
    echo "[RESULT] WSL_READY"
    echo "ACTION: proceed to Windows access and PaddleOCR deployment."
    exit 0
fi

echo ""
echo "[RESULT] WSL_NO_DISTRO"
echo "ACTION: run 'wsl --install -d Ubuntu-24.04' to register a distro."
exit 2
