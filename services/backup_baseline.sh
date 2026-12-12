#!/usr/bin/env bash
set -uo pipefail

BACKUP_DIR="/srv/company-storage/backups/manual"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
TARGET_SUBDIR="${BACKUP_DIR}/${TIMESTAMP}"

echo "Creating baseline backup in ${TARGET_SUBDIR}..."
mkdir -p "${TARGET_SUBDIR}"

# 1. MariaDB Database Dump
echo "Dumping MariaDB databases..."
docker exec company-platform-db-1 sh -c 'mariadb-dump -u root -p"$MARIADB_ROOT_PASSWORD" --all-databases --single-transaction' > "${TARGET_SUBDIR}/mariadb_all.sql"
gzip -9 "${TARGET_SUBDIR}/mariadb_all.sql"
echo "MariaDB dump completed: ${TARGET_SUBDIR}/mariadb_all.sql.gz"

# 2. Docker Compose & Environment files
echo "Backing up Docker configurations..."
mkdir -p "${TARGET_SUBDIR}/compose"
cp -a /opt/company-platform/compose.yaml "${TARGET_SUBDIR}/compose/"
cp -a /opt/company-platform/.env "${TARGET_SUBDIR}/compose/" 2>/dev/null || true

# 3. Minecraft Data & Worlds (allow exit code 1 for live active files)
echo "Archiving Minecraft data..."
tar --warning=no-file-changed --exclude='cache' --exclude='libraries' --exclude='versions' -czf "${TARGET_SUBDIR}/minecraft_worlds_${TIMESTAMP}.tar.gz" -C /srv/company-storage/company-platform minecraft || true

# 4. Voice Assistant Script & Config
echo "Archiving Jarvis voice scripts..."
mkdir -p "${TARGET_SUBDIR}/jarvis"
cp -a /srv/company-storage/openjarvis/src/scripts/jarvis_always_on.py "${TARGET_SUBDIR}/jarvis/" 2>/dev/null || true
cp -a /srv/company-storage/openjarvis/config.toml "${TARGET_SUBDIR}/jarvis/" 2>/dev/null || true

# 5. Clock Dashboard
echo "Archiving Clock Dashboard..."
tar --warning=no-file-changed -czf "${TARGET_SUBDIR}/clock_dashboard_${TIMESTAMP}.tar.gz" -C /home/aamps clock-dashboard || true

# 6. MediaMTX and Systemd service configurations
echo "Archiving systemd and mediamtx configurations..."
mkdir -p "${TARGET_SUBDIR}/systemd"
cp -a /etc/systemd/system/cctv-camera.service "${TARGET_SUBDIR}/systemd/" 2>/dev/null || true
cp -a /etc/systemd/system/mediamtx.service "${TARGET_SUBDIR}/systemd/" 2>/dev/null || true
cp -a /etc/systemd/system/openjarvis.service "${TARGET_SUBDIR}/systemd/" 2>/dev/null || true
cp -a /etc/mediamtx "${TARGET_SUBDIR}/" 2>/dev/null || true

# Fix ownership
chown -R aamps:aamps "${BACKUP_DIR}"

echo "=== BASELINE BACKUP COMPLETED SUCCESSFULLY ==="
ls -lh "${TARGET_SUBDIR}"
