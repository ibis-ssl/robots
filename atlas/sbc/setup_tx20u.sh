#!/usr/bin/env bash
# Atlas Cubie A7Zで、検証したTX20U Nano/AドライバーをDKMSへ登録する。
# USBの役割、内蔵Wi-Fi、接続先やIPは変更しない。反映は次回のUSB列挙時。
set -euo pipefail
export LC_ALL=C
export PATH="/usr/sbin:/usr/bin:/sbin:/bin"

commit=b6a299b4fe95cb6a37eec27a6c3b21cbaa6abfa8
version=1.19.21-86
pkg=rtl8852bu/$version
src=/usr/src/rtl8852bu-$version
archive_sha=1e2c757184274976c9c5b722a9450dcf95ca09f25d10e08a9404eca702f9fbc3
conf=/etc/modprobe.d/atlas-tx20u.conf
options='options 8852bu rtw_switch_usb_mode=0 ifname=tx20u%d'
kernel=$(uname -r)
alias_id=usb:v35BCp0108d0000dc00dsc00dp00icFFiscFFipFFin00

fail() {
    echo "$*" >&2
    exit 1
}

# 導入済みでも毎回、現在のカーネル用の実体と自動ロード条件を検査する。
check_module() {
    local file=$1 key
    [[ $(modinfo -F name "$file") == 8852bu ]] || fail "モジュール名が一致しません"
    [[ $(modinfo -F vermagic "$file") == "$kernel "* ]] || fail "カーネルが一致しません"
    modinfo -F alias "$file" | grep -iFx 'usb:v35BCp0108d*dc*dsc*dp*icFFiscFFipFFin*' >/dev/null ||
        fail "TX20UのUSB IDがありません"
    for key in rtw_switch_usb_mode ifname; do
        modinfo -F parmtype "$file" | grep "^$key:" >/dev/null || fail "モジュール設定がありません。$key"
    done
}

prepare_source() {
    local archive=${1:-}
    if [[ -z $archive ]]; then
        git init -q "$tmp/driver"
        git -C "$tmp/driver" fetch -q --depth=1 https://github.com/morrownr/rtl8852bu-20250826.git "$commit"
        git -C "$tmp/driver" -c core.autocrlf=false archive --prefix="rtl8852bu-$version/" "$commit" > "$tmp/src.tar"
    else
        gzip -dc -- "$archive" > "$tmp/src.tar"
    fi
    echo "$archive_sha  $tmp/src.tar" | sha256sum -c - || fail "固定版と異なるため展開しません"
    if [[ -e $src || -L $src ]]; then
        tar -xf "$tmp/src.tar" -C "$tmp"
        [[ -d $src && ! -L $src ]] && diff -qr --no-dereference "$tmp/rtl8852bu-$version" "$src" ||
            fail "$src は既存の別ソースです。上書きしません"
    else
        sudo tar --no-same-owner --no-same-permissions -xf "$tmp/src.tar" -C /usr/src
    fi
}

[[ $# -le 1 && ${1:-} != -* ]] || fail "使い方  bash atlas/sbc/setup_tx20u.sh [固定版.tar.gz]"
(( EUID != 0 )) || fail "一般ユーザーで実行してください"
[[ $kernel == 6.6.98-8-aw2511 && $(uname -m) == aarch64 &&
   $(tr -d '\0' </proc/device-tree/model) == 'Radxa Cubie A7Z' ]] || fail "未検証の機種・カーネルです"
python3 -c 'import json,sys; sys.exit(json.load(open("/etc/ibis-robot/device.json")).get("profile") != "atlas-cubie-a7z")' ||
    fail "先にAtlas A7Zの機体登録を確認してください"
[[ -f /lib/modules/$kernel/build/Makefile ]] || fail "稼働カーネルのヘッダーがありません"
for dep in dkms modinfo modprobe make gcc usb_modeswitch; do
    command -v "$dep" >/dev/null || fail "$dep がありません。SETUP.mdを確認してください"
done
if [[ -e $conf || -L $conf ]]; then
    [[ -f $conf && ! -L $conf && $(cat "$conf") == "$options" ]] || fail "既存の $conf を上書きしません"
fi
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
status=$(sudo dkms status "$pkg" -k "$kernel")
if [[ $status != *": installed" ]]; then
    if modinfo 8852bu >/dev/null 2>&1 || modprobe -R "$alias_id" >/dev/null 2>&1; then
        fail "既存の対応ドライバーを確認してください"
    fi
    prepare_source "${1:-}"
    if [[ -z $(sudo dkms status "$pkg") ]]; then
        sudo dkms add "$pkg"
    fi
    if [[ $status != *": built" ]]; then
        sudo nice -n 15 dkms build "$pkg" -k "$kernel" -j 2
    fi
    # DebianのDKMSはカーネルに応じて.koを圧縮する。
    modules=("/var/lib/dkms/$pkg/$kernel/$(uname -m)/module/"8852bu.ko*)
    [[ ${#modules[@]} == 1 && -f ${modules[0]} ]] || fail "ビルド結果を確認できません"
    check_module "${modules[0]}"
else
    check_module 8852bu
fi
if [[ ! -f $conf ]]; then
    printf '%s\n' "$options" > "$tmp/options"
    sudo install -o root -g root -m 0644 "$tmp/options" "$conf"
fi
if [[ $status != *": installed" ]]; then
    sudo dkms install "$pkg" -k "$kernel"
fi
check_module 8852bu
[[ $(modprobe -R "$alias_id") == 8852bu ]] || fail "自動ロード候補が一意に決まりません"
sudo dkms status "$pkg" -k "$kernel"
echo "登録を確認しました。次の起動時にTX20Uを認識するとロードします。"
