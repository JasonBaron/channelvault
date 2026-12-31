#!/bin/sh
# Dedicated Linux amd64 encoder for SDR H.264 to HEVC trials.
# Keep the full yt-dlp FFmpeg build for playback, audio, previews and VMAF.
set -eu
dest=$1
work=$(mktemp -d)
cd "$work"
ff=8.1.4
headers=13.0.19.0
curl --proto '=https' --proto-redir '=https' -fsSL --retry 4 "https://ffmpeg.org/releases/ffmpeg-$ff.tar.xz" -o ff.tar.xz
curl --proto '=https' --proto-redir '=https' -fsSL --retry 4 "https://codeload.github.com/FFmpeg/nv-codec-headers/tar.gz/refs/tags/n$headers" -o nv.tgz
sha256sum -c - <<'HASH'
8155bdaf6640bfcec206d543a152832d1737a225eb64edf7d9e4f912f0f04bac  ff.tar.xz
86d15d1a7c0ac73a0eafdfc57bebfeba7da8264595bf531cf4d8db1c22940116  nv.tgz
HASH
tar -xf ff.tar.xz
tar -xf nv.tgz
make -C "nv-codec-headers-n$headers" PREFIX="$work/headers" install
export PKG_CONFIG_PATH="$work/headers/lib/pkgconfig"
cd "ffmpeg-$ff"
./configure --disable-autodetect --disable-network --disable-doc \
    --disable-debug --disable-ffplay --disable-ffprobe --disable-everything \
    --enable-ffnvcodec --enable-nvenc --enable-encoder=hevc_nvenc \
    --enable-decoder=h264,aac,wrapped_avframe,rawvideo \
    --enable-protocol=file,pipe --enable-demuxer=mov --enable-muxer=mp4,null \
    --enable-parser=h264,aac --enable-bsf=aac_adtstoasc,h264_mp4toannexb \
    --enable-indev=lavfi --enable-filter=color,format,scale,null,anull,fps  # codespell:ignore anull
make -j"${BUILD_JOBS:-4}" ffmpeg
./ffmpeg -hide_banner -encoders 2>/dev/null | grep -w hevc_nvenc
install -m 755 ffmpeg "$dest"
