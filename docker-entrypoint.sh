#!/bin/sh
set -eu

mkdir -p /var/www/baikal/config /var/www/baikal/Specific/db
chown -R www-data:www-data /var/www/baikal/config /var/www/baikal/Specific

exec docker-php-entrypoint "$@"
