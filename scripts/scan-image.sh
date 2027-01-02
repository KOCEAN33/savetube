#!/usr/bin/env bash
# Scans an image of the Docker engine and fails on a high or critical vulnerability that has a fix. One
# without a fix would stop every release until its distribution ships one.
set -euo pipefail

docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
  ghcr.io/aquasecurity/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36 \
  image --no-progress --scanners vuln --ignore-unfixed --exit-code 1 --severity HIGH,CRITICAL "$1"
