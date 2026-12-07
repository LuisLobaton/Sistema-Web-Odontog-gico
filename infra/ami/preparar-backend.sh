#!/usr/bin/env bash
set -euo pipefail

revision="${ODONTO_REVISION:?Indica el commit de GitHub}"
if [[ ! "$revision" =~ ^[0-9a-f]{40}$ ]]; then
  echo "La revisión debe ser un SHA de Git completo." >&2
  exit 1
fi

sudo dnf install -y docker git postgresql16
sudo systemctl enable --now docker.service
sudo systemctl enable amazon-ssm-agent.service

for binary in python3 aws psql amazon-ssm-agent; do
  command -v "$binary" > /dev/null
done
version="$(amazon-ssm-agent -version | awk '{print $NF}')"
if [[ "$(printf '%s\n' 3.3.40.0 "$version" | sort -V | head -n 1)" != 3.3.40.0 ]]; then
  echo "La AMI base requiere SSM Agent 3.3.40.0 o posterior." >&2
  exit 1
fi

build_dir="$(mktemp -d)"
trap 'rm -rf -- "$build_dir"' EXIT
sudo install -d -m 0755 /etc/odonto
curl --fail --silent --show-error --location \
  https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem \
  --output "$build_dir/rds-ca.pem"
sudo install -m 0444 "$build_dir/rds-ca.pem" /etc/odonto/rds-ca.pem

git -C "$build_dir" init --quiet
git -C "$build_dir" fetch --quiet --depth 1 https://github.com/LuisLobaton/Sistema-Web-Odontog-gico.git "$revision"
git -C "$build_dir" checkout --quiet --detach FETCH_HEAD
test "$(git -C "$build_dir" rev-parse HEAD)" = "$revision"
sudo docker build --tag odontologia-backend:release "$build_dir"
sudo docker run --rm --network none odontologia-backend:release serve --help >/dev/null
