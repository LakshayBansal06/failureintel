PY ?= python
TASK = $(PY) scripts/tasks.py

.PHONY: setup up seed dev test e2e benchmark report reindex mlflow gen-api import-ims

setup:
	$(TASK) setup
up:
	$(TASK) up
seed:
	$(TASK) seed
dev:
	$(TASK) dev
test:
	$(TASK) test
e2e:
	$(TASK) e2e
benchmark:
	$(TASK) benchmark
report:
	$(TASK) report
reindex:
	$(TASK) reindex
mlflow:
	$(TASK) mlflow
gen-api:
	$(TASK) gen-api
import-ims:
	$(TASK) import-ims
