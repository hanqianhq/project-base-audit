PY   ?= python3
ROOT ?= .

.PHONY: dev test check

dev:            ## 体检：make dev ROOT=~/code
	$(PY) scripts/audit.py --root "$(ROOT)"

test:           ## 自测：造样本项目验证评分逻辑
	$(PY) tests/selftest.py

check: test     ## 改完跑这个：自测 + 语法检查
	$(PY) -m py_compile scripts/audit.py scripts/html_report.py
