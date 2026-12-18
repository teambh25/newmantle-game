#!/bin/sh
# Issue the first Let's Encrypt certificate on a fresh server.
# Run from the repository root before `docker-compose up -d`.
#
# NOTE: This script was rewritten for the current setup (hardcoded
# nginx/newmantle.conf, no template) and has NOT been run since the rewrite.
# Check each step manually the first time you use it.
set -eu

# Read only the two values we need instead of exporting the whole .env.
SERVER_URL=$(sed -n 's/^SERVER_URL=//p' .env | tr -d "\"' ")
EMAIL=$(sed -n 's/^EMAIL=//p' .env | tr -d "\"' ")

if [ -z "$SERVER_URL" ] || [ -z "$EMAIL" ]; then
    echo "SERVER_URL and EMAIL must be set in .env" >&2
    exit 1
fi

# nginx/newmantle.conf has the domain hardcoded, so it must match the
# certificate being issued, or nginx will fail to find the certificate.
if ! grep -q "server_name $SERVER_URL;" nginx/newmantle.conf; then
    echo "SERVER_URL ($SERVER_URL) does not match server_name in nginx/newmantle.conf" >&2
    exit 1
fi

mkdir -p certbot/conf certbot/www

# nginx cannot start before the certificate exists (its 443 block points at
# the certificate files), so use certbot's standalone server on port 80.
# Port 80 must be free: stop nginx first if it is running.
# --entrypoint overrides the renew loop defined for the certbot service.
sudo docker-compose run --rm -p 80:80 --entrypoint certbot certbot \
    certonly --standalone \
    -d "$SERVER_URL" --email "$EMAIL" \
    --agree-tos --no-eff-email --non-interactive

# Renewal is handled by the certbot service in docker-compose.yml.
# To test renewal manually:
# sudo docker-compose run --rm --entrypoint certbot certbot renew --dry-run
