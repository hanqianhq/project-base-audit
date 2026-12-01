PY   ?= python
ROOT ?= .

.PHONY: dev test

dev:            ## 体检：make dev ROOT=~/code
	$(PY) scripts/audit.py --root "$(ROOT)"

test:           ## 自测：造样本项目验证评分逻辑
	$(PY) tests/selftest.py
