#!/bin/bash
# Install or update the application. Safe to run again: an existing
# /etc/gvz.ini is never overwritten.
set -euo pipefail
cd "$(dirname "$0")"

CONFIG=/etc/gvz.ini
# group of the user that runs the application, it has to read the config
GROUP="${GVZ_GROUP:-www-data}"

python3 -m venv .venv
.venv/bin/pip install -e .

if [ -e "$CONFIG" ]; then
    echo "Keeping existing $CONFIG"
    if [ -n "$(find "$CONFIG" -perm /o=rwx)" ]; then
        echo "WARNING: $CONFIG contains secrets and is accessible for all users." >&2
        echo "         Fix with: chown root:$GROUP $CONFIG && chmod 640 $CONFIG" >&2
    fi
else
    if ! getent group "$GROUP" > /dev/null; then
        echo "Group $GROUP does not exist. Set GVZ_GROUP to the group of the user that runs the application." >&2
        exit 1
    fi
    secret_key=$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(50))')
    # create the file without access for others before the secret is written
    (umask 077 && sed "s/^secret_key = .*/secret_key = $secret_key/" config.ini > "$CONFIG")
    chown "root:$GROUP" "$CONFIG"
    chmod 640 "$CONFIG"
    echo "Created $CONFIG with a new secret key, readable for root and group $GROUP"
fi

if grep -q -E '^password *= *changeme *$' "$CONFIG"; then
    echo "Set the database password in $CONFIG (or remove the [database] section to use SQLite)," >&2
    echo "then run this script again." >&2
    exit 1
fi

.venv/bin/python src/manage.py collectstatic --noinput \
    || echo "WARNING: collectstatic failed, static files were not collected" >&2
.venv/bin/python src/manage.py migrate
