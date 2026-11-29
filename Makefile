PYTHON ?= .venv/bin/python

.PHONY: run

run:
	PYTHONPATH=src $(PYTHON) -m bookbot
