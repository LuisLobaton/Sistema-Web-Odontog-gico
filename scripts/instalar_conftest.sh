#!/usr/bin/env bash
set -euo pipefail

install_dir="$1"
mkdir -p "$install_dir"
archive="$install_dir/conftest.tgz"
curl --fail --silent --show-error --location \
  https://github.com/open-policy-agent/conftest/releases/download/v0.65.0/conftest_0.65.0_Linux_x86_64.tar.gz \
  --output "$archive"
printf '%s  %s\n' 67f54077f51405558420e26b227a641c62c010fbc3bd168bca3a450a2541d32c "$archive" | sha256sum -c -
tar -xzf "$archive" -C "$install_dir" conftest
