# アプリのリンク時に日付と版を固定位置へ埋め込む。
execute_process(COMMAND python "${CMAKE_CURRENT_LIST_DIR}/../../../cm4/firmware/fw_identity.py"
    "${CMAKE_CURRENT_LIST_DIR}/.." OUTPUT_VARIABLE id OUTPUT_STRIP_TRAILING_WHITESPACE
    COMMAND_ERROR_IS_FATAL ANY)
file(WRITE "${OUT}" "-Wl,--defsym=fw_build_id=${id}")
