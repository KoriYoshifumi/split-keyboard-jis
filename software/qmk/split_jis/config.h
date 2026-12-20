// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

// どちらの手かは、組み立て時に INIT_EE_HANDS_LEFT / RIGHT で決める (../../build.sh)
#define EE_HANDS

// 左右の通信。TXとRXの入れ替えは右手側の基板で済んでいるので、設定は左右同じ
#define SERIAL_USART_FULL_DUPLEX
#define SERIAL_USART_TX_PIN GP0
#define SERIAL_USART_RX_PIN GP1
