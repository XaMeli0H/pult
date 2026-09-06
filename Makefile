.DEFAULT_GOAL := help

test: ## Прогнать тесты
	uv run pytest

run: ## Открыть пульт на 127.0.0.1:7777
	uv run pult

help: ## Показать список целей
	@grep -E '^[a-z-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

.PHONY: test run help
