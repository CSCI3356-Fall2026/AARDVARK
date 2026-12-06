#!/usr/bin/env python3
"""Publish a reviewed local image only to a verified private personal package."""
import getpass
import json
import subprocess
import sys
import urllib.error
import urllib.request
import ssl
import certifi

OWNER = "Pafos1k"
PACKAGE = "bc-social"


def main():
    if subprocess.check_output(["git", "branch", "--show-current"], text=True).strip() != "deployment/render":
        sys.exit("Use deployment/render.")
    subprocess.run(["git", "diff", "--exit-code"], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["git", "diff", "--cached", "--exit-code"], check=True, stdout=subprocess.DEVNULL)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    image = f"ghcr.io/{OWNER.lower()}/{PACKAGE}:{revision}"
    subprocess.run(["docker", "image", "inspect", image], check=True, stdout=subprocess.DEVNULL)
    token = getpass.getpass("GitHub classic token (write:packages + read:packages; hidden): ")
    if not token:
        sys.exit("No token supplied.")

    def request(path):
        req = urllib.request.Request("https://api.github.com" + path, headers={
            "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "bc-social-release",
        })
        with urllib.request.urlopen(req, timeout=30, context=ssl.create_default_context(cafile=certifi.where())) as response:
            return json.load(response)

    try:
        if request("/user")["login"].lower() != OWNER.lower():
            sys.exit("Authenticate as Pafos1k.")
        try:
            existing = request(f"/users/{OWNER}/packages/container/{PACKAGE}")
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
        else:
            if existing["visibility"] != "private":
                sys.exit("Refusing to publish: existing package is not private.")
        # GHCR's first CLI publication defaults to private; do not associate a repo.
        import os
        import tempfile
        with tempfile.TemporaryDirectory(prefix="bc-social-registry-") as config:
            os.chmod(config, 0o700)
            host = os.environ.get("DOCKER_HOST") or subprocess.check_output(
                ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True).strip()
            if not host.startswith("unix://"):
                sys.exit("Publishing helper requires a local Unix Docker socket.")
            env = dict(os.environ, DOCKER_CONFIG=config, DOCKER_HOST=host)
            subprocess.run(["docker", "login", "ghcr.io", "--username", OWNER, "--password-stdin"],
                           input=token, text=True, env=env, check=True, stdout=subprocess.DEVNULL)
            subprocess.run(["docker", "push", image], env=env, check=True)
        if request(f"/users/{OWNER}/packages/container/{PACKAGE}")["visibility"] != "private":
            sys.exit("Privacy verification failed; do not deploy.")
    except urllib.error.HTTPError as exc:
        sys.exit(f"GitHub authorization failed (HTTP {exc.code}); no token was printed.")
    print(f"Verified PRIVATE: {image}")
    subprocess.run(["docker", "image", "inspect", "--format", "{{index .RepoDigests 0}}", image], check=True)


if __name__ == "__main__":
    main()
