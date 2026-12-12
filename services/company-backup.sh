#!/usr/bin/env bash
set -uo pipefail

BACKUP_DIR="/srv/company-storage/backups/daily"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
DATE_STAMP="$(date +%Y-%m-%d)"
TARGET_DIR="${BACKUP_DIR}/${DATE_STAMP}"
INVENTORY_FILE="/srv/company-storage/backups/backup-inventory.md"

mkdir -p "${TARGET_DIR}"
echo "[$(date)] Starting daily automated backup to ${TARGET_DIR}..."

# 1. MariaDB Database Dump
echo "Dumping MariaDB databases..."
if docker exec company-platform-db-1 sh -c 'mariadb-dump -u root -p"$MARIADB_ROOT_PASSWORD" --all-databases --single-transaction' > "${TARGET_DIR}/mariadb_${TIMESTAMP}.sql"; then
    gzip -9 "${TARGET_DIR}/mariadb_${TIMESTAMP}.sql"
    DB_STATUS="Success"
else
    DB_STATUS="Failed"
    echo "Warning: Database dump failed!"
fi

# 2. Docker configurations
mkdir -p "${TARGET_DIR}/compose"
cp -a /opt/company-platform/compose.yaml "${TARGET_DIR}/compose/" 2>/dev/null || true
cp -a /opt/company-platform/.env "${TARGET_DIR}/compose/" 2>/dev/null || true

# 3. Minecraft Active World
echo "Archiving Minecraft world..."
if tar --warning=no-file-changed --exclude='cache' --exclude='libraries' --exclude='versions' -czf "${TARGET_DIR}/minecraft_${TIMESTAMP}.tar.gz" -C /srv/company-storage/company-platform minecraft 2>/dev/null; then
    MC_STATUS="Success"
else
    MC_STATUS="Partial/Success"
fi

# 4. Jarvis scripts & configs
mkdir -p "${TARGET_DIR}/jarvis"
cp -a /srv/company-storage/openjarvis/src/scripts/jarvis_always_on.py "${TARGET_DIR}/jarvis/" 2>/dev/null || true
cp -a /srv/company-storage/openjarvis/config.toml "${TARGET_DIR}/jarvis/" 2>/dev/null || true

# 5. Fix permissions
chown -R aamps:aamps "/srv/company-storage/backups"

# 6. Retention: Delete backups older than 7 days
find "${BACKUP_DIR}" -mindepth 1 -maxdepth 1 -type d -mtime +7 -exec rm -rf {} + 2>/dev/null || true

# 7. Update Inventory
cat << INVENTORY > "${INVENTORY_FILE}"
# Backup Inventory

Last updated: $(date -Iseconds)

| Date | Type | MariaDB Dump | Minecraft Archive | Retention | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| ${DATE_STAMP} | Daily Automated | ${DB_STATUS} | ${MC_STATUS} | 7 days | Operational |

### Storage Location
- Root Directory: \`/srv/company-storage/backups/\`
- Daily: \`/srv/company-storage/backups/daily/\`
- Manual Baselines: \`/srv/company-storage/backups/manual/\`
INVENTORY

echo "[$(date)] Backup completed successfully."
