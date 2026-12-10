#!/usr/bin/env bash
# Equivalente Linux de iniciar.bat: levanta la app y abre el navegador en http://localhost:8097
cd "$(dirname "$(readlink -f "$0")")" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo "Primera vez: creando entorno e instalando dependencias..."
    python3 -m venv .venv && .venv/bin/pip install -r requirements.txt || exit 1
fi
PUERTO="${AUTO_PUERTO:-8097}"
( sleep 2; xdg-open "http://localhost:$PUERTO" >/dev/null 2>&1 ) &
exec .venv/bin/python -m app
