# Runs what CI runs. Needs the tools in requirements-dev.txt, installed in
# .venv or on PATH.
BIN := $(if $(wildcard .venv/bin/pytest),.venv/bin/,)

SHELL_SCRIPTS = node/make-card.sh node/install.sh node/firstboot/adsb-firstboot \
	$(wildcard node/scripts/*.sh) case/build.sh hub/install.sh $(wildcard hub/scripts/*.sh) \
	$(wildcard hub/ingest/*.sh) attic/usbip/usbip-watchdog attic/usbip/usbip-attach-rtlsdr \
	tests/test_hub_install.sh

.PHONY: check test lint

check: test lint

test:
	$(BIN)pytest -q tests case/tests

lint:
	$(BIN)shellcheck -x $(SHELL_SCRIPTS)
