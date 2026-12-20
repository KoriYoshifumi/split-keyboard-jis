#!/usr/bin/env bash
# 使い方: scan_test.sh <組み立て済みのvial-qmk> <check_firmware.py が出した .h>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
t=$(mktemp -d)
cp "$2" "$t/board_keys.h"
cat > "$t/gpio.h" <<'H'
#pragma once
#include <stdint.h>
#include <stdbool.h>
typedef uint8_t pin_t;
#define NO_PIN ((pin_t)~0)
enum { GP0, GP1, GP2, GP3, GP4, GP5, GP6, GP7, GP8, GP9, GP10, GP11, GP12, GP13, GP14 };
void gpio_set_pin_output(pin_t); void gpio_write_pin_low(pin_t); void gpio_write_pin_high(pin_t);
void gpio_set_pin_input_high(pin_t); int gpio_read_pin(pin_t);
H
echo '#define ATOMIC_BLOCK_FORCEON' > "$t/atomic_util.h"
mkdir "$t/split_common"
for h in split_common/split_util split_common/transactions; do echo 'extern bool isLeftHand; void transport_master(matrix_row_t[], matrix_row_t[]);' > "$t/$h.h"; done
cp "$1/quantum/matrix.c" "$1/quantum/matrix.h" "$t/"     # 同じフォルダの gpio.h を使わせる
gcc -O1 -Wall -DSPLIT_KEYBOARD ${DEF:-} -include "$1"/.build_LEFT/obj_split_jis_vial/src/info_config.h \
    -I"$t" -I"$1/quantum" "$here/scan_test.c" "$t/matrix.c" -o "$t/scan"
"$t/scan"
