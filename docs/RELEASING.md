# Releasing

A release is a git tag such as `v0.12.0`. Pushing the tag makes GitHub Actions test the code, build and **sign** the container
images (amd64 and arm64), and publish a GitHub Release with notes from [CHANGELOG.md](../CHANGELOG.md). **Nothing is published until
a tag is pushed**, and only the maintainer should push one. Installs that have update checks on will see a stable release
within a day and (Docker + updater) apply it when idle. That is why a release is **checked and rehearsed** (below) as soon as the
workflow finishes, and why new work goes out as a beta first.

## Cutting a release

1. **Pick the version** (semver; while 0.x anything may change; the stable release is currently 0.12.0). Edit
   `backend/lorapedia/__init__.py` (`__version__`, the only place) and move the `## [Unreleased]` items in `CHANGELOG.md` into a new
   `## [X.Y.Z] - YYYY-MM-DD` section. Promoting a beta that was tested is exactly this: the beta's code with only the version and the
   CHANGELOG section changed.
2. `cd backend && pytest -q` and `python3 scripts/release_check.py check vX.Y.Z` should pass (CI runs both), and so should
   `cd frontend && npx tsc --noEmit && npm run build`.
3. Merge to `main` through a normal pull request or push; CI must be green (`tests.yml` runs on every push to `main` and `beta` and
   on every pull request: the backend tests on Python 3.11, 3.12 and 3.13, the frontend build, and a Docker job that builds both
   images, runs the app read-only and unprivileged, runs `scripts/compose_smoke.sh` on the compose file, and checks that cosign works
   inside the hardened updater container).
4. **Tag the commit at the tip of `main`** and push the tag:
   ```bash
   git switch main && git pull
   git tag -a vX.Y.Z -m "LoRaPedia X.Y.Z" && git push origin vX.Y.Z
   ```
5. Watch the **release** workflow (`gh run watch`). When it finishes, **check what was published and rehearse an update**
   (the next two sections). Do not leave a release unchecked: nodes take it within a day.
6. **First release only:** GitHub may create the two packages (`lorapedia`, `lorapedia-updater`) as *private*. Make them public once
   (Packages → each → Package settings → Change visibility) or no install can pull them.

Both images are tagged `X.Y.Z`; a stable release is also tagged `X.Y` and `latest`. A version with a hyphen (`1.0.0-rc.1`) is
published as a **pre-release**: it does not get `latest` or `X.Y`, and installs never update to it (only a beta-channel node receives a
`-beta.N` one).

## Checking what was published

Do this for every release, stable or beta, once the workflow has finished. Nothing here changes a running node. Use a scratch folder.

1. **The compose file.** The release carries the `docker-compose.yml` it was made with and a `SHA256SUMS` file:
   ```bash
   gh release download vX.Y.Z -p docker-compose.yml -p SHA256SUMS && sha256sum -c SHA256SUMS
   ```
2. **Both images are signed by this release workflow, for this tag.** Run cosign from its container if the computer has none (there
   is no cosign on a normal host); it is the version the updater image is built with:
   ```bash
   for img in lorapedia lorapedia-updater; do
     docker run --rm gcr.io/projectsigstore/cosign:v3.1.4 verify \
       --certificate-identity https://github.com/TeamHarrisCali/LoRaPedia/.github/workflows/release.yml@refs/tags/vX.Y.Z \
       --certificate-oidc-issuer https://token.actions.githubusercontent.com ghcr.io/teamharriscali/$img:X.Y.Z
   done
   ```
3. **The released compose file runs the released image** (not only the compose file in the working tree: that is how the 0.1.8 compose
   file, which crash-looped the app, passed every other check). From a checkout:
   ```bash
   SMOKE_PORT=18000 SMOKE_NO_RADIO=1 scripts/compose_smoke.sh ghcr.io/teamharriscali/lorapedia:X.Y.Z /path/to/the/downloaded/docker-compose.yml
   ```
   It starts the app from that file in a throwaway compose project, waits for healthy, and checks that the app runs as the unprivileged
   user (uid 10001) with no capabilities and no-new-privileges, then removes everything. `SMOKE_NO_RADIO=1` stops it picking up a real radio.
4. **The order GitHub lists releases in** (for a beta, see "Beta numbers" below): `gh api "repos/TeamHarrisCali/LoRaPedia/releases?per_page=5" --jq '.[].tag_name'`.

## Rehearsing the update

The update path is what every node runs by itself, so it is rehearsed with **released** artifacts, a **copy** of real data, and the
**old updater**. An app update never replaces the updater container, so nodes in the field keep running old ones: the rehearsal uses an
old one, `ghcr.io/teamharriscali/lorapedia-updater:0.1.6`, because that is the updater that will actually apply the release. (A bad
update once left a node down: its compose file crash-looped the app and the roll-back failed too, so an update path is run, not assumed.)

1. **Record first.** The live node's version, channel and `last_update` (`GET /api/updates/status`), and the image behind the
   `lorapedia-rollback:previous` tag (`docker image inspect lorapedia-rollback:previous --format '{{.Id}}'`). That tag is **one tag
   for the whole computer**: every update, in any stack, moves it.
2. **A trial stack, never the live one.** Copy the compose file and `.env` into a scratch folder and run it under its own lowercase
   project name (for example `lprehearse`) with `-p`, on another port, with the previous release's app image and the **0.1.6 updater**
   image (`LORAPEDIA_UPDATER_IMAGE`). Fill its data volume with a copy of the live data (set the allowlist in the copy to a made-up node id so it
   answers nobody) and keep it away from the radio (`LORAPEDIA_DEVICE_DIR: /nonexistent` in an override): a trial that holds the radio
   stops the live node opening it. Mount nothing by a relative path in its override: the updater runs Compose from inside its own
   container, where `./` is not your folder.
3. **Update it the way a node does:** Settings → Updates → Check now → Update now (on the beta channel for a beta). Expect: the updater
   reports pulling, verifying, applying, done; the app comes back healthy at the new version; settings, the question log and the
   library are still there.
4. **Compare, then restore.** The rehearsal moved `lorapedia-rollback:previous`. Compare it with what you recorded (and with the live
   node's real previous image, the image of the version it ran before its latest update). If it differs, put it back
   (`docker tag <image id> lorapedia-rollback:previous`) to what it was at that moment; never to an older remembered value. A live node
   that updated itself during the rehearsal has a correct tag already.
5. **Clean up:** `docker compose -p NAME down -v` (run it twice if the updater recreated the app container in between), and remove
   the scratch folder.

## Beta releases (the `beta` branch)

Work that is not ready for everyone lives on the `beta` branch, and is published as pre-releases that only nodes on the **beta
channel** receive (Settings → Updates). Stable releases still come only from `main`. One feature, one beta; the maintainer tests it
on a real node, and only when it works is it promoted to a stable release (the steps above). Day-to-day work happens on a
`development` branch, not on `beta` or `main`.

```bash
git switch development                            # do the work here
# edit backend/lorapedia/__init__.py to X.Y.Z-beta.N and add a "## [X.Y.Z-beta.N]" section to CHANGELOG.md
python3 scripts/release_check.py check vX.Y.Z-beta.N
git push origin development:beta                  # CI runs on every push to beta: wait until it is green
git tag -a vX.Y.Z-beta.N -m "LoRaPedia X.Y.Z-beta.N" && git push origin vX.Y.Z-beta.N     # the tagged commit is the tip of beta
```

A beta is checked and rehearsed like any release (the two sections above). The beta channel is the first test: a node on it takes a
new beta by itself within a day.

**Beta numbers and GitHub's list.** GitHub's release list compares `beta.10` as text, so it lists `v0.2.0-beta.10` *below* `beta.2`. An app
or updater that reads only the first few releases then never sees it: that is what hid 0.2.0-beta.10 from every node (they read 5). The
app and updater now read the newest 100 releases and choose the highest version themselves, numerically (`0.10.0` above `0.9.0`), so a
name such as `v0.10.0-beta.1` or `v0.11.0-beta.1` works, as the stable 0.10.0, 0.11.0 and 0.12.0 releases did. Installs older than 0.3.0-beta.1
still read 5, so for them a pre-release must be listed in the top five: **keep the beta number at 9 or below and raise the minor version
instead** (`v0.13.0-beta.1`, ..., `v0.13.0-beta.9`, then `v0.14.0-beta.1`; a stable 0.12.0 is followed by `v0.13.0-beta.1`). After publishing,
check the order the API gives (`gh api "repos/TeamHarrisCali/LoRaPedia/releases?per_page=5" --jq '.[].tag_name'`): the new tag
should be among the first five, and in `?per_page=100`, which is what current installs read.

The workflow accepts a tag whose name contains `-beta.` from the tip of `beta` (or `main`); a stable tag must be on `main`, and any
other pre-release name is refused for the beta branch. The release is marked as a pre-release and `latest` does not move. The app
and updater accept exactly `vX.Y.Z-beta.N` on the beta channel and nothing else. To release the finished work, merge `beta` into
`main` (a pull request), set the plain version, and cut a normal release: nodes on the beta channel then move up to it, because a
final release sorts above its own betas (their updater then installs it as an ordinary update). Keep `main` merged back into `beta` now
and then so they do not drift apart.

## What the workflow does (`.github/workflows/release.yml`)

| Job | Does | Permissions |
|---|---|---|
| `verify` | tag is exactly `v` + `__version__`; CHANGELOG has a section for it; the tagged commit is on `main` (a `-beta.N` tag may instead be on `beta`); makes the notes, a copy of `docker-compose.yml` and its `SHA256SUMS` | read |
| `test` | backend tests (Python 3.12) and the frontend build (typecheck and build) | read |
| `images` | builds and pushes both images (`lorapedia` and `lorapedia-updater`, multi-arch), **signs each by digest with cosign (keyless)** (retried up to three times if GitHub's signing service stumbles), attests build provenance | packages, id-token, attestations (the only job) |
| `publish` | `gh release create` with the notes, `docker-compose.yml` and `SHA256SUMS`; `--prerelease` for any version with a hyphen | contents: write (the only job); **checks nothing out and runs none of our code** |

Every third-party action is pinned to a commit SHA, no secret is used except the run's own short-lived token, and the tag name
reaches a shell only through an environment variable. `tests/test_release.py` fails if any of that is weakened.

## What protects a release, and what does not

The workflow's checks stop a *mistaken* release (wrong number, forgotten changelog, an unmerged branch). They do **not** stop a
malicious person who can push to the repository: a workflow run from a tag uses the workflow file *at that tag*, so an edited
`release.yml` could skip every check, and Actions would still sign the result with the repository's identity. Because the
updater trusts exactly that identity, **who can create `v*` tags is the real control.** Do this once, before the first release:

- Settings → Rules → Rulesets → New **tag** ruleset, target `v*`, restrict creations, updates and deletions to the owner.
- Optionally a protected `release` environment with required reviewers, and immutable releases (Settings → General).
- Keep two-factor authentication on the owning account.

## If a release is bad

Fix it with a normal change and ship a **new version**; installs update to the newest. Do not edit or re-tag a published release.
If the images are dangerous, delete the release and the package version on GitHub; installs that already updated roll back only
if the new version fails its health check, so publish a fixed newer version quickly.
