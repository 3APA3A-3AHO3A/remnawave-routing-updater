# Development

See [CONTRIBUTING.md](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/CONTRIBUTING.md): project layout, dev setup and the checks CI runs (`ruff check .`, `pytest -q`). Every push to `master` and every `v*` tag publishes a multi-arch image (`amd64`, `arm64`) to [GHCR](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/pkgs/container/remnawave-routing-updater).

- [Dependabot](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/.github/dependabot.yml) opens weekly PRs for new versions of `requests`, `python-dotenv`, the base image and GitHub Actions.
- Release: bump the version in `pyproject.toml` and `routing_updater/__init__.py`, add a section to [`CHANGELOG.md`](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/CHANGELOG.md) (in Russian), then merge into `master` — [`release.yml`](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/.github/workflows/release.yml) checks the versions, publishes the image, creates the `vX.Y.Z` tag and a release with the text from the CHANGELOG. Pushing a tag by hand still works.
