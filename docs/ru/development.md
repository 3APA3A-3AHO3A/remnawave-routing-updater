# Для разработчиков

См. [CONTRIBUTING.md](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/CONTRIBUTING.md): структура проекта, окружение для разработки и проверки, которые запускает CI (`ruff check .`, `pytest -q`). Каждый push в `master` и каждый тег `v*` публикуют образ для `amd64` и `arm64` в [GHCR](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/pkgs/container/remnawave-routing-updater).

- [Dependabot](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/.github/dependabot.yml) раз в неделю открывает PR на новые версии `requests`, `python-dotenv`, базового образа и GitHub Actions.
- Релиз: поднять версию в `pyproject.toml` и `routing_updater/__init__.py`, добавить раздел в [`CHANGELOG.md`](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/CHANGELOG.md), слить в `master` — [`release.yml`](https://github.com/3APA3A-3AHO3A/remnawave-routing-updater/blob/master/.github/workflows/release.yml) проверит версии, опубликует образ, создаст тег `vX.Y.Z` и релиз с текстом из CHANGELOG. Вручную тоже можно: `git push` тега.
