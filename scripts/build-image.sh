#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
[[ "$(git branch --show-current)" == deployment/render ]] || { echo 'Use deployment/render.' >&2; exit 1; }
git diff --quiet && git diff --cached --quiet || { echo 'Review and commit tracked changes before building.' >&2; exit 1; }
command -v docker >/dev/null
docker info >/dev/null
docker buildx version >/dev/null
revision=$(git rev-parse HEAD)
image="ghcr.io/pafos1k/bc-social:${revision}"
context=$(mktemp -d)
trap 'rm -rf "$context"' EXIT
# Only committed release files enter the context; no local credentials or data.
git archive HEAD | tar -x -C "$context"
docker buildx build --platform linux/amd64 --load --tag "$image" \
    --label "org.opencontainers.image.revision=$revision" "$context"
[[ "$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image")" == linux/amd64 ]]
echo "Built $image (not published)."
