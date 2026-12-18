#!/usr/bin/env bash
# Team install for LX Engineers on Fedora CSB: machine (Ansible) then credentials (wizard).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

echo "LX Toolbox install"
echo "  clone: $ROOT"
echo "  wrappers: /usr/bin (always on PATH, including systemd user units)"
echo

if ! command -v ansible-playbook >/dev/null 2>&1; then
  echo "ansible-playbook not found — installing ansible-core (sudo)."
  sudo dnf install -y ansible-core
fi

echo "Running Ansible (sudo for RPMs, geckodriver, /usr/bin wrappers, /etc/environment)…"
ansible-playbook "$ROOT/playbooks/setup.yml" --ask-become-pass

echo
exec "$ROOT/scripts/setup-wizard.sh"
