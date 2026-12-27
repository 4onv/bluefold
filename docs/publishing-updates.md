# Publishing a desktop update

Bluefold checks the latest stable GitHub release for `Bluefold-update.json`. Its signature covers the version, desktop runtime number, and exact filenames, sizes and SHA-256 hashes of the Python wheel and five installers. Bluefold verifies the signature with the public key shipped in the client.

Version 0.0.1 starts a new release series with desktop runtime 2. Users of the previous series need a [one-time manual installation](desktop.md#updating-bluefold). Runtime 2 ignores saved runtime 1 packages. Keep historical tags intact and choose an unused tag for each release.

## Decide which components change

Keep the integer in [update-runtime.json](../desktop/update-runtime.json) for Python and web interface changes compatible with the installed desktop runtime. The wheel contains both components. Test it on the oldest supported desktop with that runtime number.

**Increase the integer before packaging** when a release requires changes to the Electron shell, native libraries, Python interpreter, bundled dependencies, WSL launcher, updater or other files outside the wheel. An older runtime then needs a full installer. Keep the number increasing across incompatible versions.

The published packages come from `npm run build:release`. A plain `npm run build` makes [Bluefold Dev](../CONTRIBUTING.md#desktop-builds), which has another application ID and other filenames, so the staging steps reject it. Never change the published ID or profile name. Installed copies depend on them.

Use the same stable `X.Y.Z` for the Python package, desktop package and lockfile. The release tag must be `vX.Y.Z`. Never replace a published release with a different build at the same version.

## Release from the signing Mac

After the reviewed version bump reaches `main`, start from a clean checkout of that commit. Use Python 3.11+, Node 24, Git, and GitHub CLI authenticated for this repository. The release tool uses the existing local signing key at `~/.config/bluefold-release/updates-v1.pem`. Keep that file outside the checkout, readable only by its owner. Never add the key to Actions, an artifact or Git.

For example, to publish the next patch after 0.0.2, first set all version fields to 0.0.3, add the first version section in CHANGELOG.md and update the README, desktop guide and website links. Then run this command once from the signing machine.

```sh
python3 checks/publish.py v0.0.3
```

This command publishes publicly. It pushes a new lightweight tag at the exact commit on `origin/main` and waits up to one hour. Keep the terminal open and let the release finish before advancing main again.

1. The [Release workflow](../.github/workflows/release.yml) checks the tag and package versions. It runs the Python suites, UI tests and desktop builds on GitHub. A manual **Run workflow** on a branch checks the same packages without creating a release. If GitHub cannot allocate hosted runners, the local command retries unfinished jobs up to twice within its one-hour window. A busy temporary Mac disk image gets one packaging retry. Test failures stop the release.
2. Actions checks the five installers and wheel, uploads a separate checksum artifact and stages the files in a draft. The signing key stays on the Mac.
3. The local command checks the run, commit, tag, artifact digest, draft and six package digests. It signs the update, verifies the signature, uploads it and rechecks the draft before publishing. Keep the release commit and signing machine trusted. The command executes the signing tool from your checkout.
4. The command deploys the tagged `site/` tree and [checks the anonymous downloads and live site](../checks/verify_release.py). A post-publication failure leaves the public release in place.

A plain tag push ends at the draft. To finish that draft, or resume a stopped release with the same commit and tag, use `python3 checks/publish.py v0.0.3 --resume`. The checksums artifact expires after one day. If it expires, recover the trusted build records before signing. Fix any build or asset mismatch before retrying. Never retag a published version.

## Manual recovery

Use the following steps only when recovering a release outside the normal pipeline.

## Prepare a draft

1. Build the wheel and run the desktop packaging workflow against the same reviewed commit. The workflow needs the draft in place before it stages the installers. Confirm that the release target and tag point to the tested commit.
2. Check the five installers and wheel against the SHA-256 values from the trusted build. Prepare `SHA256SUMS` with exactly six lines. Each line contains the lowercase digest, two spaces and the filename. Keep an independent copy of these checksums for signing.
3. Put the six packages and `SHA256SUMS` in a clean directory such as `dist/v0.0.1`. Do not add the manifest to its own input checksums.

If downloading every installer to the signing machine is impractical, use `--assets /path/to/verified-assets.json` on **both** commands below. Supply a pre-verified JSON array of the six uploaded packages, optionally including `SHA256SUMS`. Each entry needs `name`, `size` in bytes, `state` equal to `uploaded`, and `digest` in `sha256:<lowercase hex>` format. Confirm the source commit, hashes and sizes against trusted build records before signing. Downloading metadata and checksums from the same unverified draft gives no independent assurance. Keep the trusted `SHA256SUMS` in the release directory. The tool also checks every package present locally.

## Sign offline

Use a trusted, reviewed checkout and Node.js 24. Keep the existing Ed25519 private key in a protected file outside the repository and release directory. Restrict access to the signing account, using mode `0600` on Unix. Keep a secure backup. Never put the key in a build artifact, shared folder, CI job or commit. Only the [public key](../desktop/update-public.pem) ships in Bluefold. Changing it requires a migration plan for clients that already trust the previous key.

Run from the repository root. The key argument is a path to a PEM file.

```sh
version=$(node -p 'require("./desktop/package.json").version')
dir="dist/v$version"
node desktop/sign-update.cjs --dir "$dir" --key /path/to/private-signing-key.pem
node desktop/sign-update.cjs --dir "$dir" --verify
```

The tool reads the checkout's desktop version and runtime by default. Use `--version X.Y.Z` and `--runtime N` only to reproduce the metadata of a specific build. It checks the signing key against the pinned public key and verifies the signature using the same code as the desktop app. It refuses to overwrite an existing `Bluefold-update.json`. If verification fails, stop and inspect the inputs before preparing a new draft.

## Publish and check

Transfer only the signed manifest back to the release machine. Confirm the release is still a draft and upload `Bluefold-update.json` beside the five installers, wheel and `SHA256SUMS`. Compare the uploaded manifest with the signed copy and check the six package digests again. Publish as the latest stable release.

Download the public manifest and packages into a fresh directory and run `node desktop/sign-update.cjs --dir /path/to/downloads --verify` from the matching checkout. For 0.0.1, test the manual installation with a disposable profile containing a runtime 1 update. For subsequent releases, test **Check for Updates** from a previous desktop in this series. Verify the version after restarting and the ability to start again offline.

## Refresh the website

The [project website](https://bluefold-ai.github.io/bluefold/) is served from the root of the `gh-pages` branch. Its source is [site/](../site/) on `main`. Keep the five installer URLs, checksums, displayed version, and upgrade instructions in `site/index.html` consistent with the README. The example uses synthetic data from the app. Check both the links and scores with Node installed and `pytest -q tests/test_site.py`. Preview with `python -m http.server --bind 127.0.0.1 --directory site`.

After publishing a stable release, push only the reviewed site tree. From a clean checkout, confirm that the remote is correct, then run the following. A normal push will reject a concurrent deployment.

```sh
git fetch origin main gh-pages
tree=$(git rev-parse origin/main:site)
parent=$(git rev-parse origin/gh-pages)
publish=$(git commit-tree "$tree" -p "$parent" -m "Publish website from $(git rev-parse --short origin/main)")
git push origin "${publish}:refs/heads/gh-pages"
```

Check the Pages deployment, try the interactive example, and follow the download links from an anonymous session.
