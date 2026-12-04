#!/bin/sh
set -eu
umask 077

# Первый снимок создаётся сразу после инициализации схемы.
until psql -Atqc "SELECT to_regclass('public.bookings') IS NOT NULL" | grep -qx t; do
    sleep 5
done

while true; do
    day=$(date +%F)
    file="/backups/restaurant-$day.dump"
    if [ ! -s "$file" ]; then
        partial="$file.partial"
        if pg_dump --format=custom --file="$partial" && pg_restore --list "$partial" >/dev/null; then
            mv -f "$partial" "$file"
            printf '%s\n' "Резервная копия создана: $file"
        else
            rm -f "$partial"
            printf '%s\n' "Резервное копирование завершилось ошибкой" >&2
        fi
    fi
    sleep 900
done
