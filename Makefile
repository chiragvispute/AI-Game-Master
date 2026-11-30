PYTHON ?= python
PORT ?= 8000

.PHONY: run test eval

run:
	$(PYTHON) -m app.run

test:
	$(PYTHON) -m pytest -q

eval:
	$(PYTHON) eval/run_local.py
