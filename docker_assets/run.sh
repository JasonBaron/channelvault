#!/bin/bash
# ChannelVault container startup

set -e

# Bind the container interface by default. Compose controls host exposure.
if [[ ! -v CV_BIND_HOST && ! -v TA_BIND_HOST ]]; then
  export CV_BIND_HOST=0.0.0.0
fi

# stop on pending manual migration
python manage.py ta_stop_on_error

# update yt-dlp if needed
YTDLP_UPDATE_DIR=/tmp/ta-yt-dlp
update_channel="${CV_AUTO_UPDATE_YTDLP-${TA_AUTO_UPDATE_YTDLP-}}"
if [[ "${update_channel,,}" =~ ^(release|nightly)$ ]]; then
  echo "Updating yt-dlp..."
  preflag=""
  if [[ "${update_channel,,}" == "nightly" ]]; then
    preflag="--pre"
  fi

  if python -m pip install --only-binary :all: \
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
