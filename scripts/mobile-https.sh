#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

if [[ $# != 1 ]]; then
  echo "Usage: bash scripts/mobile-https.sh <Mac Wi-Fi IPv4 address>" >&2
  exit 2
fi

python=.venv/bin/python
if [[ ! -x "$python" || ! -f web/dist/index.html ]]; then
  echo "Set up the Kagopita virtual environment and run npm run build --prefix web/frontend first." >&2
  exit 1
fi
if ! command -v mkcert >/dev/null; then
  echo "Install mkcert first: brew install mkcert" >&2
  exit 1
fi

ip="$("$python" -c 'from ipaddress import IPv4Address; import sys; print(IPv4Address(sys.argv[1]))' "$1")"
if [[ "$ip" == 127.* || "$ip" == 0.0.0.0 ]]; then
  echo "Use the Mac's Wi-Fi IPv4 address so another device can reach it." >&2
  exit 2
fi

# Keep the local CA and all private keys out of Git and outside the web root.
umask 077
tls_dir="$PWD/.local-tls"
export CAROOT="$tls_dir/ca"
mkdir -p "$CAROOT"
cert="$tls_dir/$ip.pem"
key="$tls_dir/$ip-key.pem"
if [[ ! -s "$cert" || ! -s "$key" || ! -s "$CAROOT/rootCA.pem" || ! -s "$CAROOT/rootCA-key.pem" ]] ||
   ! openssl x509 -in "$cert" -checkend 86400 -noout >/dev/null 2>&1 ||
   ! openssl verify -CAfile "$CAROOT/rootCA.pem" "$cert" >/dev/null 2>&1; then
  mkcert -cert-file "$cert" -key-file "$key" "$ip"
fi

public_ca="$tls_dir/Kagopita-Local-CA.cer"
openssl x509 -in "$CAROOT/rootCA.pem" -outform DER -out "$public_ca"

echo "Mobile address: https://$ip:8443"
echo "Install and trust this public CA certificate on your test device: $public_ca"
echo "Share only the .cer file. Keep the private key files on this Mac."

env_args=()
if [[ -f .env ]]; then
  env_args=(--env-file .env)
fi

exec "$python" -m uvicorn web.app:create_app --factory --workers 1 --no-proxy-headers \
  --host "$ip" --port 8443 --ssl-certfile "$cert" --ssl-keyfile "$key" \
  ${env_args[@]+"${env_args[@]}"}
