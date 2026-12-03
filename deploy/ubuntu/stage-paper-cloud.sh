#!/usr/bin/env bash
set -euo pipefail

if [[ $(id -u) -ne 0 ]]; then
    echo "Run this installer as root."
    exit 1
fi

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
install_dir=/opt/kalshi-paper
app_dir="$install_dir/kalshi-bot"
service_user=kalshi-paper

if systemctl is-active --quiet kalshi-paper-worker.service; then
    echo "The cloud worker is active. Use the deployment already installed."
    exit 1
fi

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3-venv ca-certificates
if ! getent passwd "$service_user" >/dev/null; then
    useradd --system --user-group --home-dir "$install_dir" --shell /usr/sbin/nologin "$service_user"
fi

install -d -m 0755 "$install_dir"
cp -r "$source_dir/kalshi-bot" "$source_dir/reports" "$source_dir/research_notes" "$install_dir/"
install -d -m 0700 -o "$service_user" -g "$service_user" "$app_dir/.paper-book"
install -m 0600 -o "$service_user" -g "$service_user"     "$source_dir/historical-journal.json" "$app_dir/.paper-book/historical-journal.json"

python3 -m venv "$install_dir/venv"
"$install_dir/venv/bin/python" -m pip install --no-cache-dir --only-binary=:all: -r "$app_dir/requirements.txt"
"$install_dir/venv/bin/python" "$app_dir/paper_book.py" --help >/dev/null
"$install_dir/venv/bin/python" "$app_dir/dashboard_server.py" --help >/dev/null

install -m 0644 "$source_dir/kalshi-paper-dashboard.service" "$source_dir/kalshi-paper-worker.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now kalshi-paper-dashboard.service

for attempt in {1..15}; do
    if "$install_dir/venv/bin/python" -c 'import json, urllib.request; response = urllib.request.urlopen("http://127.0.0.1:8877/api/paper-book", timeout=2); assert "cash" in json.load(response)' 2>/dev/null; then
        echo "Cloud dashboard ready. Worker staged. Next step: transfer the local ledger."
        exit 0
    fi
    sleep 1
done

journalctl -u kalshi-paper-dashboard.service -n 30 --no-pager
exit 1
