# アプリにビルド時刻をUnix秒で記録する。
string(TIMESTAMP epoch "%s" UTC)
file(WRITE "${OUT}" "-Wl,--defsym=fw_build_id=${epoch}")
