# Development

See [CONTRIBUTING.md](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/CONTRIBUTING.md): project layout, dev setup and the checks CI runs (`ruff check .`, `pytest -q`). Every push to `master` and every `v*` tag publishes a multi-arch image (`amd64`, `arm64`) to [GHCR](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/pkgs/container/remnawave-routing-updater).

- [Dependabot](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/.github/dependabot.yml) opens weekly PRs for new versions of `requests`, `python-dotenv`, the base image and GitHub Actions.
- Release: bump the version in `pyproject.toml` and `routing_updater/__init__.py`, add a section to [`CHANGELOG.md`](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/CHANGELOG.md) (in Russian), then `git tag vX.Y.Z` and `git push origin vX.Y.Z` — [`release.yml`](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/.github/workflows/release.yml) checks the versions and creates a release with the text from the CHANGELOG.
