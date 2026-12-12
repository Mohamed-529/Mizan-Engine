QCC ?= qcc
ARCH ?= gcc_ntox86_64
CFLAGS = -V$(ARCH) -O2 -Wall -Wextra
LDFLAGS = -V$(ARCH)

BUILD_DIR = build/$(ARCH)

all: $(BUILD_DIR)/cg_workload $(BUILD_DIR)/cg_interferer

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/cg_workload: src/cg_workload.c | $(BUILD_DIR)
	$(QCC) $(CFLAGS) -o $@ $<

$(BUILD_DIR)/cg_interferer: src/cg_interferer.c | $(BUILD_DIR)
	$(QCC) $(CFLAGS) -o $@ $<

clean:
	rm -rf build

.PHONY: all clean
