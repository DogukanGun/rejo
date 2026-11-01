#!/usr/bin/env bash
# Provision the rejo VM on Azure with the az CLI (idempotent: re-running skips what exists).
#   ./deploy/azure.sh provision     create resource group, VM, static IP, firewall
#   ./deploy/azure.sh ip            print the public IP (for the DNS records)
set -euo pipefail
RG=${RG:-rejo-prod}
LOC=${LOC:-swedencentral}            # cheapest EU region for this size
VM=${VM:-rejo-vm}
SIZE=${SIZE:-Standard_D2ps_v6}        # ARM (Cobalt), 2 vCPU, 8 GB RAM: ~$55/month
IMAGE=${IMAGE:-Canonical:ubuntu-24_04-lts:server-arm64:latest}
ADMIN=${ADMIN:-rejo}
MYIP=$(curl -s https://api.ipify.org)

case "${1:-}" in
provision)
  az group create -n "$RG" -l "$LOC" -o none
  if ! az vm show -g "$RG" -n "$VM" -o none 2>/dev/null; then
    az vm create -g "$RG" -n "$VM" --image "$IMAGE" --size "$SIZE" --admin-username "$ADMIN" \
      --generate-ssh-keys --public-ip-sku Standard --public-ip-address-allocation static \
      --os-disk-size-gb 64 --storage-sku StandardSSD_LRS --custom-data "$(dirname "$0")/cloud-init.yaml" \
      --nsg-rule NONE -o none
  fi
  NSG=$(az network nsg list -g "$RG" --query "[0].name" -o tsv)
  az network nsg rule create -g "$RG" --nsg-name "$NSG" -n ssh-mine --priority 100 --access Allow --protocol Tcp \
    --direction Inbound --source-address-prefixes "$MYIP/32" --destination-port-ranges 22 -o none
  az network nsg rule create -g "$RG" --nsg-name "$NSG" -n web --priority 110 --access Allow --protocol '*' \
    --direction Inbound --destination-port-ranges 80 443 -o none
  echo "VM ready: $(az vm show -d -g "$RG" -n "$VM" --query publicIps -o tsv)"
  ;;
ip)
  az vm show -d -g "$RG" -n "$VM" --query publicIps -o tsv
  ;;
*)
  echo "usage: $0 provision|ip"; exit 1;;
esac
