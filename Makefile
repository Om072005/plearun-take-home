PYTHON ?= python3

.PHONY: test findings

test:
	$(PYTHON) -m unittest discover -s tests -v

findings:
	$(PYTHON) plearun_cli.py tests/fixtures/sample/reports/report_fictional_02.txt tests/fixtures/sample/records > findings.json
