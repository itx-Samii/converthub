#!/bin/sh
set -eu

apt-get update
apt-get install -y --no-install-recommends \
    ffmpeg \
    calibre \
    libarchive13t64 \
    libheif-examples \
    p7zip-full \
    fonts-dejavu-core \
    fonts-liberation \
    fonts-noto-core \
    libreoffice-calc \
    libreoffice-impress \
    libreoffice-writer \
    tesseract-ocr \
    tesseract-ocr-ara \
    tesseract-ocr-eng \
    tesseract-ocr-hin \
    tesseract-ocr-urd
rm -rf /var/lib/apt/lists/*
groupadd --gid 10001 converthub
useradd --gid 10001 --uid 10001 --home-dir /tmp --shell /usr/sbin/nologin converthub
install --directory --mode 0700 --owner converthub --group converthub /var/lib/converthub
