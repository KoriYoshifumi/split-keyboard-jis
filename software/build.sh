#!/usr/bin/env bash
# 左右のファームウェアを組み立てて firmware/ に置く (Linux / WSL)
# 使い方: build.sh <vial-qmkのフォルダ>   ※ qmk コマンドと arm-none-eabi-gcc が使える状態で実行する
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
qmk=$(cd "$1" && pwd)
mkdir -p "$qmk/keyboards/split_jis" "$here/firmware"
cp -r "$here/qmk/split_jis/." "$qmk/keyboards/split_jis/"
cd "$qmk"
pids=()
for side in LEFT RIGHT; do
    out=.build_$side
    make -j"$(( ($(nproc) + 1) / 2 ))" split_jis:vial BUILD_DIR="$out" SKIP_GIT=yes \
        EXTRAFLAGS="-DINIT_EE_HANDS_$side" > "$qmk/$out.log" 2>&1 & pids+=($!)
done
ok=0
for p in "${pids[@]}"; do wait "$p" || ok=1; done
for side in LEFT RIGHT; do
    [ $ok = 0 ] || tail -n 25 "$qmk/.build_$side.log"
done
[ $ok = 0 ] || exit 1
for side in LEFT RIGHT; do
    cp ".build_$side/split_jis_vial.uf2" "$here/firmware/split_jis_${side,,}.uf2"
done
ls -l "$here/firmware"
