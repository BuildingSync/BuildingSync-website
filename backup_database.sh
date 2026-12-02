#!/bin/bash

# Set PATH for cron compatibility - cron has a very limited PATH, .local contains AWS CLI
export PATH="/usr/local/bin:/home/ubuntu/.local/bin:/usr/bin:/bin:/usr/local/sbin:/usr/sbin:/sbin:$PATH"

# This backup script creates nightly database and media file backups of the BuildingSync website when running
# in a docker container. The name of the container running the database is hardcoded to look for
# *db-postgres*. This may cause an issue if several docker applications are running on the same
# system. Also, the location of the backups is hardcoded to ~/buildingsync-website-backups.

# To create nightly backups, add the following to your crontab
# 0 0 * * * /srv/buildingsync-website/backup_database.sh <db_name> <db_username> >> /home/ubuntu/buildingsync-website-backups/cron.log 2>&1

# Test with the crontab entry -- should run every minute
# * * * * * /srv/buildingsync-website/backup_database.sh  buildingsync-website buildingsync-website >> /home/ubuntu/buildingsync-website-backups/cron.log 2>&1

# Retention: every night's backup is uploaded to s3://<bucket>/buildingsync-website/<YYYY-MM-DD>/.
# Some nights are also copied (server-side, no re-upload) into tier folders:
#   Sundays             -> buildingsync-website/weekly/<YYYY-MM-DD>/
#   1st of each month   -> buildingsync-website/monthly/<YYYY-MM-DD>/
#   January 1           -> buildingsync-website/yearly/<YYYY-MM-DD>/
# Deletion is handled by S3 lifecycle rules on the bucket, not by this script:
#   prefix buildingsync-website/20        expire after 7 days   (nightly folders only)
#   prefix buildingsync-website/weekly/   expire after 31 days
#   prefix buildingsync-website/monthly/  expire after 95 days
#   prefix buildingsync-website/yearly/   no expiration (or a multi-year one)
# The nightly rule must use the "buildingsync-website/20" prefix, not "buildingsync-website/",
# so that it does not also expire the tier folders.

# Source environment variables if the file exists, will read in s3_bucket and PWs as needed
if [ -f /etc/profile.d/buildingsync.sh ]; then
    source /etc/profile.d/buildingsync.sh
fi

DB_NAME=$1
DB_USERNAME=$2
S3_BUCKET=${S3_BUCKET:-"nrel-aws-buildings-backups"}

if [[ (-z ${DB_NAME}) || (-z ${DB_USERNAME}) ]] ; then
    echo "Expecting command to be of form ./backup_database.sh <db_name> <db_username>"
    exit 1
fi

if [ -z ${S3_BUCKET} ]; then
    echo "S3_BUCKET is not set"
    echo "[ERROR]-S3_BUCKET-not-configured"
    exit 1
fi

# Check if AWS CLI is installed
if ! command -v aws &> /dev/null; then
    echo "AWS CLI is not installed or not in PATH"
    echo "[ERROR]-AWS-CLI-not-found"
    echo "To install AWS CLI:"
    echo "  curl 'https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip' -o 'awscliv2.zip'"
    echo "  unzip awscliv2.zip"
    echo "  sudo ./aws/install"
    exit 1
fi

# currently the backup directory is hard coded
BACKUP_BASE_DIR=/home/ubuntu/buildingsync-website-backups
mkdir -p ${BACKUP_BASE_DIR}

# get the run date to save as the s3 folder name and create date-specific backup directory.
# Read the date and the ISO day of week (1=Monday ... 7=Sunday) in one call so they always agree.
read -r RUN_DATE DAY_OF_WEEK <<< "$(date '+%Y-%m-%d %u')"
BACKUP_DIR=${BACKUP_BASE_DIR}/${RUN_DATE}
mkdir -p ${BACKUP_DIR}

function file_name(){
    echo ${BACKUP_DIR}/${DB_NAME}_$(date '+%Y%m%d_%H%M%S').dump
}

function media_file_name(){
    echo ${BACKUP_DIR}/${DB_NAME}_media_$(date '+%Y%m%d_%H%M%S').tgz
}

# db_password is set from the environment variables in docker-compose. The docker stack must
# be running for this command to work.
echo "docker exec $(docker ps -f "name=buildingsync-website-db-postgres-1" --format "{{.ID}}") pg_dump -U ${DB_USERNAME} -Fc ${DB_NAME} > $(file_name)"
docker exec $(docker ps -f "name=buildingsync-website-db-postgres-1" --format "{{.ID}}") pg_dump -U ${DB_USERNAME} -Fc ${DB_NAME} > $(file_name)

# Backup the media directory (uploads, especially buildingsync). In docker-land this is
# just a container volume, so create a new container with the volume attached and tar it up.
MEDIA_BACKUP_FILE=$(media_file_name)
MEDIA_BACKUP_BASENAME=$(basename "$MEDIA_BACKUP_FILE")
# Run as the current user to avoid ownership issues, ubuntu:ubuntu
CURRENT_UID=$(id -u)
CURRENT_GID=$(id -g)
echo "docker run --rm --user $CURRENT_UID:$CURRENT_GID -v buildingsync_media:/backup/media -v $BACKUP_DIR:/backup/dir/ alpine:3.19 tar zcvf /backup/dir/$MEDIA_BACKUP_BASENAME /backup/media"
docker run --rm --user $CURRENT_UID:$CURRENT_GID -v buildingsync_media:/backup/media -v $BACKUP_DIR:/backup/dir/ alpine:3.19 tar zcvf /backup/dir/$MEDIA_BACKUP_BASENAME /backup/media

# Delete backup directories older than 30 days
find ${BACKUP_BASE_DIR} -maxdepth 1 -type d -mtime +30 -name "20*" -exec rm -rf {} \;

# Upload the current date's backup folder to S3 using sync
echo "Syncing backup folder $BACKUP_DIR to s3://$S3_BUCKET/buildingsync-website/$RUN_DATE/"

# Check if backup files exist
if [ ! "$(ls -A $BACKUP_DIR)" ]; then
    echo "[ERROR]-No backup files were created"
    exit 1
fi

# Sync the entire date folder to S3
aws s3 sync "$BACKUP_DIR" "s3://$S3_BUCKET/buildingsync-website/$RUN_DATE/" --delete

if [ $? -eq 0 ]; then
    echo "[SUCCESS]-Backup folder synced to s3://$S3_BUCKET/buildingsync-website/$RUN_DATE/"
    echo "[SUCCESS]-Files uploaded: $(ls -la "$BACKUP_DIR")"
else
    echo "[ERROR]-Failed to sync backup folder to S3"
    exit 1
fi

# Copy tonight's backup into the weekly/monthly/yearly tier folders when applicable. The S3
# lifecycle rules described at the top of this file decide how long each folder is kept.
S3_BASE="s3://$S3_BUCKET/buildingsync-website"
TIERS=()
if [ "$DAY_OF_WEEK" = "7" ]; then
    TIERS+=("weekly")
fi
if [ "${RUN_DATE:8:2}" = "01" ]; then
    TIERS+=("monthly")
fi
if [ "${RUN_DATE:5:5}" = "01-01" ]; then
    TIERS+=("yearly")
fi

TIER_STATUS=0
for TIER in "${TIERS[@]}"; do
    echo "Copying $S3_BASE/$RUN_DATE/ to $S3_BASE/$TIER/$RUN_DATE/"
    if aws s3 cp --recursive "$S3_BASE/$RUN_DATE/" "$S3_BASE/$TIER/$RUN_DATE/"; then
        echo "[SUCCESS]-Copied backup to $S3_BASE/$TIER/$RUN_DATE/"
    else
        echo "[ERROR]-Failed to copy backup to $S3_BASE/$TIER/$RUN_DATE/"
        TIER_STATUS=1
    fi
done
exit $TIER_STATUS
