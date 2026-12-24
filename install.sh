#!/bin/bash
python3 -m venv .venv
source .venv/bin/activate
pip3 install -e .
cp config.ini /etc/gvz.ini
./src/manage.py collectstatic
./src/manage.py migrate
