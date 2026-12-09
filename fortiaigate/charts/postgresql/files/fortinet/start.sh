set -eu
umask 077

fail() {
    echo "PostgreSQL: $*" >&2
    exit 1
}

export PGPORT="$POSTGRESQL_PORT_NUMBER"
hba_file=/etc/fortiaigate/postgresql/pg_hba.conf
[ -s "$hba_file" ] || fail "configured pg_hba.conf is missing or empty: $hba_file"

marker=.fortiaigate-postgresql17-initialized
if [ -e "$POSTGRESQL_VOLUME_DIR/data/PG_VERSION" ] || [ -e "$POSTGRESQL_VOLUME_DIR/PG_VERSION" ]; then
    fail "legacy storage detected; use a new PostgreSQL claim for a fresh installation"
fi
[ ! -L "$PGDATA" ] || fail "data directory must not be a symlink: $PGDATA"
if [ -e "$PGDATA/PG_VERSION" ]; then
    [ -s "$PGDATA/PG_VERSION" ] && [ "$(cat "$PGDATA/PG_VERSION")" = 17 ] && [ -f "$PGDATA/$marker" ] ||
        fail "unrecognized or incomplete PostgreSQL data directory"
else
    [ "$FAIG_PG_UPGRADE" = no ] ||
        fail "empty data directory during upgrade; check the PostgreSQL claim"

    admin_password=${POSTGRES_POSTGRES_PASSWORD:-}
    if [ -n "${POSTGRES_POSTGRES_PASSWORD_FILE:-}" ]; then
        admin_password=$(cat "$POSTGRES_POSTGRES_PASSWORD_FILE")
    fi
    app_password=${POSTGRES_PASSWORD:-}
    if [ -n "${POSTGRES_PASSWORD_FILE:-}" ]; then
        app_password=$(cat "$POSTGRES_PASSWORD_FILE")
    fi
    [ -n "$admin_password" ] && [ -n "$app_password" ] ||
        fail "missing administrator or application password"

    if [ -e "$PGDATA" ]; then
        rmdir -- "$PGDATA" || fail "data directory is not empty or cannot be prepared: $PGDATA"
    fi

    bootstrap=$(mktemp -d)
    initializing=
    cleanup_bootstrap() {
        if [ -n "$initializing" ]; then
            if pg_ctl -D "$initializing" status >/dev/null 2>&1; then
                pg_ctl -D "$initializing" -m fast -w stop || return 1
            fi
            rm -rf -- "$initializing"
        fi
        rm -rf -- "$bootstrap"
    }
    trap cleanup_bootstrap EXIT
    trap 'exit 1' HUP INT TERM
    initializing=$(mktemp -d "$POSTGRESQL_VOLUME_DIR/.fortiaigate-init.XXXXXX")

    printf '%s\n' "$admin_password" > "$bootstrap/password"
    initdb -D "$initializing" --username=postgres --pwfile="$bootstrap/password" \
        --encoding=UTF8 --locale=C.UTF-8 --auth=scram-sha-256
    rm -f "$bootstrap/password"

    # Only the bootstrap process can connect before the roles and database exist.
    pg_ctl -D "$initializing" -o "-c listen_addresses='' -c unix_socket_directories=$bootstrap -c shared_preload_libraries=pgaudit" -w start
    FAIG_APP_PASSWORD="$app_password" PGPASSWORD="$admin_password" \
        psql -X -h "$bootstrap" -U postgres -d postgres --set ON_ERROR_STOP=1 <<'SQL'
\getenv app_user POSTGRES_USER
\getenv app_password FAIG_APP_PASSWORD
\getenv dbname POSTGRES_DATABASE
CREATE ROLE :"app_user" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
CREATE DATABASE :"dbname" OWNER :"app_user";
SQL
    PGDATABASE="$POSTGRES_DATABASE" PGPASSWORD="$admin_password" \
        psql -X -h "$bootstrap" -U postgres --set ON_ERROR_STOP=1 -c 'CREATE EXTENSION pgaudit'
    pg_ctl -D "$initializing" -m fast -w stop
    touch "$initializing/$marker"
    # Both paths are on the same claim. A pod restart sees either a finished
    # database or no PGDATA directory it needs to recover.
    [ ! -e "$PGDATA" ] && [ ! -L "$PGDATA" ] || fail "data directory already exists: $PGDATA"
    mv -T -- "$initializing" "$PGDATA"
    initializing=
    cleanup_bootstrap
    trap - EXIT HUP INT TERM
    unset admin_password app_password
fi

# Kubernetes may add group permissions when it remounts the volume.
chmod 0700 "$PGDATA" || fail "cannot restrict data directory permissions: $PGDATA"

set -- postgres -D "$PGDATA" -c "port=$PGPORT" -c 'listen_addresses=*' -c unix_socket_directories=/run/postgresql \
    -c "hba_file=$hba_file" -c "max_connections=${POSTGRESQL_MAX_CONNECTIONS:-128}" -c "log_hostname=$POSTGRESQL_LOG_HOSTNAME" \
    -c "log_connections=$POSTGRESQL_LOG_CONNECTIONS" -c "log_disconnections=$POSTGRESQL_LOG_DISCONNECTIONS" \
    -c "client_min_messages=$POSTGRESQL_CLIENT_MIN_MESSAGES"
if [ -n "${POSTGRESQL_LOG_LINE_PREFIX:-}" ]; then
    set -- "$@" -c "log_line_prefix=$POSTGRESQL_LOG_LINE_PREFIX"
fi
if [ -n "${POSTGRESQL_LOG_TIMEZONE:-}" ]; then
    set -- "$@" -c "log_timezone=$POSTGRESQL_LOG_TIMEZONE"
fi
if [ -n "${POSTGRESQL_SHARED_PRELOAD_LIBRARIES:-}" ]; then
    set -- "$@" -c "shared_preload_libraries=$POSTGRESQL_SHARED_PRELOAD_LIBRARIES"
fi
if [ -n "${POSTGRESQL_PGAUDIT_LOG:-}" ]; then
    set -- "$@" -c "pgaudit.log=$POSTGRESQL_PGAUDIT_LOG" -c "pgaudit.log_catalog=$POSTGRESQL_PGAUDIT_LOG_CATALOG"
fi

if [ "$POSTGRESQL_ENABLE_TLS" = yes ]; then
    set -- "$@" -c ssl=on -c "ssl_cert_file=$POSTGRESQL_TLS_CERT_FILE" -c "ssl_key_file=$POSTGRESQL_TLS_KEY_FILE" \
        -c "ssl_prefer_server_ciphers=$POSTGRESQL_TLS_PREFER_SERVER_CIPHERS"
    if [ -n "${POSTGRESQL_TLS_CA_FILE:-}" ]; then
        set -- "$@" -c "ssl_ca_file=$POSTGRESQL_TLS_CA_FILE"
    fi
    if [ -n "${POSTGRESQL_TLS_CRL_FILE:-}" ]; then
        set -- "$@" -c "ssl_crl_file=$POSTGRESQL_TLS_CRL_FILE"
    fi
fi
exec "$@"
