#!/bin/bash
# startup script inside the container for tubearchivist

set -e

# stop on pending manual migration
python manage.py ta_stop_on_error

# update yt-dlp if needed
YTDLP_UPDATE_DIR=/tmp/ta-yt-dlp
if [[ "${TA_AUTO_UPDATE_YTDLP,,}" =~ ^(release|nightly)$ ]]; then
  echo "Updating yt-dlp..."
  preflag=""
  if [[ "${TA_AUTO_UPDATE_YTDLP,,}" == "nightly" ]]; then
    preflag="--pre"
  fi

  if python -m pip install \
    --no-cache-dir \
    --target="$YTDLP_UPDATE_DIR" \
    --upgrade \
    $preflag \
    "yt-dlp[default]"
  then
    export PYTHONPATH="$YTDLP_UPDATE_DIR${PYTHONPATH:+:$PYTHONPATH}"
  else
    echo "yt-dlp update failed, using bundled version"
  fi
fi

# django setup
python manage.py migrate

# ta setup
python manage.py ta_envcheck
python manage.py ta_connection
python manage.py ta_startup

exec python supervisor.py
