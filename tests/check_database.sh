#!/usr/bin/env bash
# Loads the .sql files into a database container and checks the chatbot login.
# Usage: tests/check_database.sh <container name or id>
set -euo pipefail
db="$1"

root() { docker exec -i "$db" mysql -uroot -pci_only "$@"; }
bot() { docker exec -i "$db" mysql -uchatbot_ro -pchatbot_dev_only rag_company -Ne "$1"; }

for file in database/0*.sql; do
  root < "$file"
  echo "Loaded $file"
done

orders=$(bot "SELECT COUNT(*) FROM orders WHERE created_at >= '2026-11-01' AND created_at < '2026-12-01'")
[ "$orders" = "22" ] || { echo "Expected 22 orders in November, got $orders"; exit 1; }
echo "Reading works"

must_be_denied() {
  local output
  if output=$(bot "$1" 2>&1); then echo "NOT BLOCKED: $1"; exit 1; fi
  grep -q "command denied" <<< "$output" || { echo "Wrong error: $output"; exit 1; }
  echo "Blocked: $1"
}
must_be_denied "DELETE FROM orders"
must_be_denied "UPDATE products SET stock = 0"
must_be_denied "SELECT * FROM salaries"
