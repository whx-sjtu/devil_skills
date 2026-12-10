#!/bin/bash
# Set up the Crusoe GPU pool for YOUR account, from your own computer.
# It runs cgp on the login node through any of the keys in this skill's ssh_key/ folder.
#
#   bash install.sh          install rules + start the keeper and publish services
#   bash install.sh check    only report whether the services are running
#
# Host defaults to crusoe-v3 from ~/.ssh/config. Override with CGP_HOST.
set -u
HOST="${CGP_HOST:-crusoe-v3}"
CGP=/shared_nfs/crusoe-pool/bin/cgp

if [ "${1:-}" != "check" ]; then
  echo "Installing crusoe-pool for your account on $HOST ..."
  if ! ssh -o BatchMode=yes "$HOST" "$CGP install && $CGP service start"; then
    echo "install failed. Check that ssh to $HOST works without a password: ssh $HOST hostname" >&2
    exit 1
  fi
fi

echo
echo "Services on $HOST (cgp-keep and cgp-publish should both say 'active running'):"
ssh -o BatchMode=yes "$HOST" "$CGP service status"
echo
echo "Done. Use the pool from this PC with: ssh $HOST $CGP status"
