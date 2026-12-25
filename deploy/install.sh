#!/usr/bin/env bash
# Puts the bot on a Linux server. Run it in the folder of the bot: sudo bash deploy/install.sh
# You can run it again to change the token or the address of the website: the wallet is never replaced.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "$(id -u)" -ne 0 ]; then
    echo "Run it with sudo: sudo bash deploy/install.sh"
    exit 1
fi

if ! docker compose version > /dev/null 2>&1; then
    echo "Docker is missing, installing it from get.docker.com"
    curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
    sh /tmp/get-docker.sh
    rm /tmp/get-docker.sh
fi

# Everything there is to keep is in data/, and only the bot (user 1000) and root can read it
mkdir -p data
if [ -f .env ] && [ ! -L .env ]; then
    mv -n .env data/.env
fi
touch data/.env
ln -sfn data/.env .env      # Docker Compose looks for it here
chown -R 1000:1000 data
chmod 700 data
chmod 600 data/.env

docker compose build
docker compose run --rm --no-deps bot python main.py setup
docker compose up -d --force-recreate
sleep 8
docker compose logs --tail 20
echo
echo "The bot runs, and starts again alone after a crash or a reboot."
echo "See what it says: docker compose logs -f"
