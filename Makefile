PYTHON ?= python

.PHONY: test calibrate calibrate-full build-fe package

test:
	$(PYTHON) -m pytest -q

calibrate:
	$(PYTHON) -m beastmatch calibrate --quick --out calibration-results.json

calibrate-full:
	$(PYTHON) -m beastmatch calibrate --fit --out calibration-results.json

build-fe:
	npm --prefix frontend run build

package: build-fe
	$(PYTHON) -m PyInstaller packaging/beastmatch.spec --noconfirm
