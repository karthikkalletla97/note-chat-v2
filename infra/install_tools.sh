#!/usr/bin/env bash
# Installs Terraform and the AWS command line, for the codespace. Safe to run again.
set -euo pipefail

version=1.17.3
download=$(mktemp -d)
trap 'rm -rf "$download"' EXIT
cd "$download"

file="terraform_${version}_linux_amd64.zip"
curl -fsSLO "https://releases.hashicorp.com/terraform/$version/$file"
curl -fsSL "https://releases.hashicorp.com/terraform/$version/terraform_${version}_SHA256SUMS" |
  grep "$file" | sha256sum --check --quiet
unzip -q "$file"
sudo install terraform /usr/local/bin/

curl -fsSL -o aws.zip https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip
unzip -q aws.zip
sudo ./aws/install --update

terraform version
aws --version
