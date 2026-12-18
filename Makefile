BUILD_DIR := build
BIN := $(BUILD_DIR)/freertos_sched_sim

# Live single run with any parameters, e.g.
#   make sim                                  (medium task set, RMS priorities)
#   make sim PRIO1=2 PRIO3=4                  (inverted)
#   make sim P1=45 C1=12 PRIO1=1 PRIO2=4 PRIO3=3 HORIZON=1000
# Higher PRIO number = higher FreeRTOS priority. Valid priorities: 1..6.
P1 ?= 50
P2 ?= 100
P3 ?= 200
C1 ?= 12
C2 ?= 24
C3 ?= 40
PRIO1 ?= 4
PRIO2 ?= 3
PRIO3 ?= 2
HORIZON ?= 1000
RUN_ID ?= cli_p$(P1)-$(P2)-$(P3)_c$(C1)-$(C2)-$(C3)_prio$(PRIO1)$(PRIO2)$(PRIO3)_h$(HORIZON)
CLI_DIR := results/cli_runs
# Reuse the saved calibration so repeated runs are comparable (0 = calibrate now).
ITERS_PER_TICK ?= $(shell python3 -c "import json;print(json.load(open('results/summary/calibration.json'))['iters_per_tick'])" 2>/dev/null || echo 0)

.PHONY: all build clean calibrate demo experiments analyze report presentation sim setup serve

all: build

build:
	cmake -S . -B $(BUILD_DIR) -DCMAKE_BUILD_TYPE=Release
	cmake --build $(BUILD_DIR) -j4

calibrate: build
	./$(BIN) --calibrate-only

demo: build
	python3 scripts/run_demo.py

experiments: build
	python3 scripts/run_experiments.py

analyze:
	python3 scripts/analyze_and_plot.py

report:
	python3 scripts/generate_report_pdf.py

presentation:
	python3 scripts/generate_presentation.py

sim: $(BIN)
	@mkdir -p $(CLI_DIR)
	./$(BIN) --policy custom \
		--p1 $(P1) --p2 $(P2) --p3 $(P3) \
		--c1 $(C1) --c2 $(C2) --c3 $(C3) \
		--prio1 $(PRIO1) --prio2 $(PRIO2) --prio3 $(PRIO3) \
		--horizon-ticks $(HORIZON) --iters-per-tick $(ITERS_PER_TICK) \
		--out-dir $(CLI_DIR) --run-id $(RUN_ID)
	python3 scripts/show_misses.py $(RUN_ID) --dir $(CLI_DIR)

$(BIN):
	$(MAKE) build

clean:
	rm -rf $(BUILD_DIR)

# ---- RT·Lab web app: backend (compiler + runner + analysis) and the new frontend -------------
PY := $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
PORT ?= 8765

# One-time setup, no root needed: venv + Python deps (+ cmake/ninja/zig-cc if no C compiler is installed).
setup:
	./rtlab.sh setup

# Start the app:  make serve   (or ./rtlab.sh serve)   then open http://127.0.0.1:8765
serve:
	PORT=$(PORT) ./rtlab.sh serve
