FROM debian:bookworm-slim AS release

ARG BAIKAL_VERSION=0.12.1
ARG BAIKAL_SHA256=0449abb72b151d39d9c08c63cb83a05d9e9adb065b1165ef6786b0b6a13d203c

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl unzip \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    test -n "$BAIKAL_VERSION"; \
    test -n "$BAIKAL_SHA256"; \
    curl --fail --location --retry 3 \
        "https://github.com/sabre-io/Baikal/releases/download/${BAIKAL_VERSION}/baikal-${BAIKAL_VERSION}.zip" \
        --output /tmp/baikal.zip; \
    printf '%s  %s\n' "$BAIKAL_SHA256" /tmp/baikal.zip | sha256sum --check -; \
    unzip -q /tmp/baikal.zip -d /release; \
    test -f /release/baikal/vendor/autoload.php

FROM php:8.4-apache-bookworm

COPY --from=release /release/baikal/ /var/www/baikal/
COPY apache-baikal.conf /etc/apache2/sites-available/000-default.conf
COPY docker-entrypoint.sh /usr/local/bin/baikal-entrypoint

RUN set -eux; \
    cp "$PHP_INI_DIR/php.ini-production" "$PHP_INI_DIR/php.ini"; \
    a2enmod rewrite; \
    chmod +x /usr/local/bin/baikal-entrypoint; \
    chown -R www-data:www-data /var/www/baikal/config /var/www/baikal/Specific; \
    php -r 'foreach (["dom", "mbstring", "PDO", "pdo_sqlite", "xml", "xmlreader", "xmlwriter", "zlib"] as $ext) { if (!extension_loaded($ext)) { fwrite(STDERR, "Missing extension: $ext\n"); exit(1); } }'; \
    php -r 'require "/var/www/baikal/vendor/autoload.php";'

WORKDIR /var/www/baikal

ENTRYPOINT ["baikal-entrypoint"]
CMD ["apache2-foreground"]
