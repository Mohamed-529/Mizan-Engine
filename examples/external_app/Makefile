QCC ?= qcc
ARCH ?= gcc_ntox86_64
BUILD_DIR = build

all: $(BUILD_DIR)/ext_sensor_baseline $(BUILD_DIR)/ext_sensor_candidate

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/ext_sensor_baseline: src/ext_sensor_node.c | $(BUILD_DIR)
	$(QCC) -V$(ARCH) -O2 -Wall -Wextra -DENABLE_REGRESSION=0 -o $@ $<

$(BUILD_DIR)/ext_sensor_candidate: src/ext_sensor_node.c | $(BUILD_DIR)
	$(QCC) -V$(ARCH) -O2 -Wall -Wextra -DENABLE_REGRESSION=1 -o $@ $<

clean:
	rm -rf $(BUILD_DIR)

.PHONY: all clean
