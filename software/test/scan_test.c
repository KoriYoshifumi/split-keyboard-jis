// SPDX-License-Identifier: GPL-2.0-or-later
// QMKのキー読み取り (quantum/matrix.c) をPC上で動かし、基板の配線を模擬して押したキーだけが反応するか調べる
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "matrix.h"

struct key { int hand, rg, cg, r, c; } keys[] = {
#include "board_keys.h"
};
enum { N = sizeof keys / sizeof *keys };
bool isLeftHand;
uint8_t thisHand, thatHand;
matrix_row_t raw_matrix[MATRIX_ROWS], matrix[MATRIX_ROWS];
static bool down[N], low[32];

void gpio_set_pin_output(pin_t p) { (void)p; }
void gpio_write_pin_low(pin_t p) { if (p >= 32) exit(3); low[p] = true; }
void gpio_write_pin_high(pin_t p) { low[p] = false; }
void gpio_set_pin_input_high(pin_t p) { if (p >= 32) exit(3); low[p] = false; }
// 電流は 行→スイッチ→ダイオード→列。列がLで、つながるキーが押されていれば行もLになる。逆向きには伝わらない
int gpio_read_pin(pin_t p) {
    if (low[p]) return 0;
    for (int i = 0; i < N; i++)
        if (down[i] && keys[i].hand == !isLeftHand && keys[i].rg == p && low[keys[i].cg]) return 0;
    return 1;
}
void matrix_output_select_delay(void) {}
void matrix_output_unselect_delay(uint8_t l, bool k) { (void)l; (void)k; }
bool matrix_post_scan(void) { return false; }
void matrix_init_kb(void) {}
void debounce_init(uint8_t n) { (void)n; }
bool debounce(matrix_row_t raw[], matrix_row_t out[], uint8_t n, bool ch) { memcpy(out, raw, n * sizeof *raw); return ch; }
void transport_master(matrix_row_t a[], matrix_row_t b[]) { (void)a; (void)b; }

static void check(void) {
    matrix_row_t want[MATRIX_ROWS] = {0};
    matrix_scan();
    for (int i = 0; i < N; i++)
        if (down[i] && keys[i].hand == !isLeftHand) want[keys[i].r + keys[i].hand * 5] |= 1 << keys[i].c;
    if (memcmp(want, matrix, sizeof want)) { puts("NG"); exit(1); }
}

int main(void) {
    long n = 0;
    if (N != 70) return 2;
    for (int h = 0; h < 2; h++) {
        isLeftHand = !h;
        matrix_init();
        for (int i = 0; i < N; i++)
            for (int j = i; j < N; j++) { down[i] = down[j] = true; check(); n++; down[i] = down[j] = false; check(); }
        for (int t = 0; t < 100000; t++) { for (int i = 0; i < N; i++) down[i] = rand() % 6 == 0; check(); n++; }
        memset(down, 0, sizeof down);
    }
    printf("%d keys, %ld patterns OK\n", N, n);
}
