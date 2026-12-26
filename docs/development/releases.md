# Releasing ZenCad

## Trial build

Choose **Actions → Release → Run workflow** on the branch to test, or run
`gh workflow run release.yml --ref master`. A manual run always skips both
publish jobs, even when the selected ref is a tag.

When branch CI is already testing the same commit, use the optional
`quick` checkbox or add `-f quick=true` to the command. This keeps both
standalone builds, all archive tests, the wheel and sdist build, and the
Linux package checks. The headless, upgrade and Windows/macOS GUI matrices
run in branch CI. Tag pushes run all three matrices for Linux and Windows.
macOS checks continue separately on branches and pull requests. The Python
package still supports macOS.

The workflow checks version consistency and runs the same Python package
matrix as branch CI. In parallel it builds standalone applications on
Windows x86-64 and Linux x86-64. The Linux tests run the extracted tar.gz
and the AppImage under Xvfb with software rendering. The Windows tests run
the extracted executable, including Qt startup, without creating an OpenGL
viewer. Check 3D rendering on Windows hardware before a public release.

Download the four artifacts from the completed run. The wheel and source
distribution are in `zencad-distributions`. Extract `standalone-linux`,
`standalone-windows` and `standalone-checksums` together and run
`sha256sum --check SHA256SUMS` to verify the three standalone files.
See the [standalone instructions](../../tools/standalone/README.md) for
local build and test commands.

## Publish only on GitHub

Use this route if PyPI already has the version or you only want standalone
downloads. It requires Actions read access and repository contents write
access for the publishing job. It uses no PyPI credentials.

1. Run **Release** manually on `master` at the commit to publish.
   The `quick` option is fine. Wait for the run and the Windows and Linux jobs
   of **Python package** at the same commit to succeed. The standalone release
   can proceed while macOS runners are queued.
2. Copy the numeric ID from the Release run URL. Select **Publish GitHub
   release** on `master` and enter the ID and optional release notes.
   The equivalent CLI command is
   `gh workflow run publish-github.yml --ref master -f run_id=RUN_ID -F notes=@notes.md`.
   Omit the notes argument to use only generated notes.
3. This creates a public release with the three tested archives and their
   checksums. The workflow reads the version from the build commit, checks
   the files and creates the tag at that commit, even if `master` has advanced.
   An existing tag must point to the exact build commit. The workflow never
   moves a tag or replaces an existing release. Normally leave tag creation
   to this workflow, since pushing a tag yourself starts the combined
   publication below.

If GitHub rejects tag creation with HTTP 403 after workflow files have changed
since the build, a maintainer can create the tag at the verified build commit.
For a GitHub-only release, cancel the combined **Release** run triggered by
that push before publishing, then run **Publish GitHub release** with the
original build ID. Check the [GitHub release API permissions](https://docs.github.com/en/rest/releases/releases#create-a-release)
when diagnosing this error.

## One-time setup for automatic PyPI publication

1. Create a GitHub Actions environment named `pypi`. Restrict it to release
   tags and configure reviewers as appropriate. Limit who can create or
   change release tags in repository rules.
2. In [PyPI publishing settings](https://pypi.org/manage/project/zencad/settings/publishing/),
   add a [Trusted Publisher](https://docs.pypi.org/trusted-publishers/using-a-publisher/)
   for owner `mirmik`, repository `zencad`, workflow `release.yml` and
   environment `pypi`. The workflow uses OIDC without a stored PyPI token.
3. Allow the GitHub release job to request `contents: write`. Only the two
   publishing jobs request elevated permissions.

## Publish to PyPI and GitHub together

1. Set the same new `X.Y.Z` in `pyproject.toml` and `zencad/version.py`.
   Keep the upgrade smoke baseline in `python-package.yml` at the previous
   published version. Commit and push the changes, then check the trial run.
2. From the tested commit, validate and push its tag. This **publishes**
   to PyPI and GitHub Releases. Use Python 3.12 for the version helper.

   ```sh
   version=$(python tools/release_version.py) || exit 1
   git tag -a "v$version" -m "ZenCad $version" && git push origin "refs/tags/v$version"
   ```

3. After the matrix and all standalone checks pass, the workflow uploads
   the tested wheel and sdist to PyPI. It then creates a GitHub release
   with the AppImage, tar.gz, ZIP, checksums and generated notes.

## Recovery

A failed build or verification blocks publication. For a transient failure,
use **Re-run failed jobs** on the original tag run. If PyPI authentication
fails, check the exact Trusted Publisher fields and environment, then retry.
If PyPI succeeded and GitHub failed, retry only the failed jobs. Check for
an existing draft or partial release first. If PyPI accepted only part of
the upload, compare its file hashes with the original run artifacts and
recover only the missing file through an authorized maintainer. Never move
a published tag or reuse a published version for different files. For
source fixes, prepare a new version and tag.
