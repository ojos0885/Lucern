; Lucern · 澄灯 for Windows installer. Built by package.mjs, which defines
; SOURCE (packaged app folder), OUTFILE, ICON, VERSION and FILEVERSION.
; Installs for the current user only, so no administrator prompt.

Unicode true
!include "MUI2.nsh"
!include "nsDialogs.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "${PAYLOAD}"
AllowSkipFiles off

!define APP "Lucern"
!define EXE "Lucern.exe"
!define REG "Software\Lucern"
!define UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\Lucern"

Name "${APP}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\${APP}"
InstallDirRegKey HKCU "${REG}" "InstallDir"
RequestExecutionLevel user
ManifestLongPathAware true
SetCompressor /SOLID lzma
BrandingText "Lucern for Windows v${VERSION}"

VIProductVersion "${FILEVERSION}"
VIAddVersionKey "ProductName" "${APP}"
VIAddVersionKey "FileDescription" "Lucern for Windows v${VERSION} Setup"
VIAddVersionKey "CompanyName" "Lucern Project"
VIAddVersionKey "LegalCopyright" "Copyright Lucern Project. Licensed under Apache-2.0."
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "FileVersion" "${FILEVERSION}"

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXE}"
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipOnUpdate
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_PAGE_CUSTOMFUNCTION_PRE SkipOnUpdate
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
UninstPage custom un.DataCleanupPage un.DataCleanupPageLeave
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "SimpChinese"

LangString CLOSE_RETRY ${LANG_ENGLISH} "Lucern is still in use. Close Lucern, including its tray icon, then retry. The existing installation has been preserved."
LangString CLOSE_RETRY ${LANG_SIMPCHINESE} "Lucern 仍被占用。请从系统托盘退出 Lucern 后重试。原安装文件已保留。"
LangString INSTALL_FAILED ${LANG_ENGLISH} "Could not install Lucern. Check disk space, close Lucern and retry in a dedicated folder."
LangString INSTALL_FAILED ${LANG_SIMPCHINESE} "安装未完成。请检查磁盘空间，退出 Lucern 后在专用目录重试。"
Var TransactionDir
Var StageDir
Var BackupDir
Var RestoreFailed
Var ExistingApp
Var FailStep
Var UpdateMode
Var AutoStartLaunched

Function .onInit
  StrCpy $UpdateMode "0"
  StrCpy $AutoStartLaunched "0"
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/UPDATE" $R1
  IfErrors _init_done
  StrCpy $UpdateMode "1"
  SetAutoClose true
_init_done:
FunctionEnd

Function SkipOnUpdate
  ${If} $UpdateMode == "1"
    Abort
  ${EndIf}
FunctionEnd

Function LaunchAutostartIfRequested
  ${If} $AutoStartLaunched == "1"
    Return
  ${EndIf}
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/AUTOSTART" $R1
  IfErrors _launch_autostart_skip
  StrCpy $AutoStartLaunched "1"
  Exec '"$INSTDIR\${EXE}"'
_launch_autostart_skip:
FunctionEnd
LangString RESTORE_FAILED ${LANG_ENGLISH} "Close other programs. Files still in use could not be restored. The backup is in $BackupDir."
LangString RESTORE_FAILED ${LANG_SIMPCHINESE} "部分文件仍被占用，未能自动还原。请关闭其他程序。原文件备份位于 $BackupDir。"
LangString UN_DATA_TITLE ${LANG_ENGLISH} "Learning Data Options"
LangString UN_DATA_TITLE ${LANG_SIMPCHINESE} "学习数据清理选项"
LangString UN_DATA_SUBTITLE ${LANG_ENGLISH} "Runtime caches are cleaned automatically. Your notes, quizzes, knowledge bases, offline AI models, and settings are preserved by default."
LangString UN_DATA_SUBTITLE ${LANG_SIMPCHINESE} "可重建运行时缓存会自动清理。您的笔记、错题、知识库、离线 AI 模型与设置默认完整保留。"
LangString UN_DATA_CHECKBOX ${LANG_ENGLISH} "Also delete my learning data (notes, quizzes, knowledge bases, and settings)"
LangString UN_DATA_CHECKBOX ${LANG_SIMPCHINESE} "同时删除我的学习数据（笔记、错题、知识库与设置）"
LangString UN_MODEL_CHECKBOX ${LANG_ENGLISH} "Also delete downloaded offline AI models and voice packs"
LangString UN_MODEL_CHECKBOX ${LANG_SIMPCHINESE} "删除已下载的离线 AI 模型与语音包"

Var UnDeleteDataCheckbox
Var UnDeleteLearningData
Var UnDeleteModelCheckbox
Var UnDeleteModelCache

Function un.DataCleanupPage
  !insertmacro MUI_HEADER_TEXT $(UN_DATA_TITLE) $(UN_DATA_SUBTITLE)
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ; Unchecked by default (and /S silent mode never sets UnDeleteLearningData = 1 or UnDeleteModelCache = 1)
  ${NSD_CreateCheckbox} 0 12u 100% 16u $(UN_DATA_CHECKBOX)
  Pop $UnDeleteDataCheckbox
  ${NSD_SetState} $UnDeleteDataCheckbox ${BST_UNCHECKED}
  ${NSD_CreateCheckbox} 0 32u 100% 16u $(UN_MODEL_CHECKBOX)
  Pop $UnDeleteModelCheckbox
  ${NSD_SetState} $UnDeleteModelCheckbox ${BST_UNCHECKED}
  nsDialogs::Show
FunctionEnd

Function un.DataCleanupPageLeave
  ${NSD_GetState} $UnDeleteDataCheckbox $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $UnDeleteLearningData "1"
  ${Else}
    StrCpy $UnDeleteLearningData "0"
  ${EndIf}
  ${NSD_GetState} $UnDeleteModelCheckbox $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $UnDeleteModelCache "1"
  ${Else}
    StrCpy $UnDeleteModelCache "0"
  ${EndIf}
FunctionEnd

; ADR-A2 §7.1: Gracefully stop any running/tray-minimized Lucern instance via
; --quit-if-running before replacing or removing executables (48s wait budget
; aligned with Electron safetyExit=44s; 5s fast fallback for pre-A2 versions).
!macro GracefulStopLucern
  !define _GSL_UID ${__LINE__}
  IfFileExists "$INSTDIR\${EXE}" 0 _lucern_stop_done_${_GSL_UID}
    DetailPrint "Closing Lucern gracefully..."
    ; Read a JSON boolean, before the running process can remove its lock.
    ; Malformed, absent, false and string values get the short wait budget.
    StrCpy $R1 10
    nsExec::ExecToStack /TIMEOUT=5000 `"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "foreach ($$app in 'Lucern','Open DeepTutor') { try { $$p = Join-Path $$env:LOCALAPPDATA ($$app + '\workspace\data\user\.runtime\desktop-runtime.json'); $$flag = (Get-Content -Raw -Encoding UTF8 -LiteralPath $$p -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop).supports_quit_flag; if ($$flag -is [bool] -and $$flag -eq $$true) { exit 0 } } catch {} }; exit 1"`
    Pop $0
    Pop $1
    ${If} $0 == "0"
      StrCpy $R1 96
    ${EndIf}
    nsExec::ExecToLog /TIMEOUT=5000 '"$INSTDIR\${EXE}" --quit-if-running'
    Pop $0
  _poll_lock_${_GSL_UID}:
    StrCpy $R0 0
  _poll_loop_${_GSL_UID}:
    ; Exclusive GENERIC_WRITE + OPEN_EXISTING. Never create a missing exe.
    System::Call 'kernel32::CreateFileW(w "$INSTDIR\${EXE}", i 0x40000000, i 0, p 0, i 3, i 0, p 0) p .r2'
    StrCmp $2 -1 _still_locked_${_GSL_UID}
    System::Call 'kernel32::CloseHandle(p r2)'
    Goto _lucern_stop_done_${_GSL_UID}
  _still_locked_${_GSL_UID}:
    IntOp $R0 $R0 + 1
    IntCmp $R0 $R1 _poll_timeout_${_GSL_UID} 0 _poll_timeout_${_GSL_UID}
    Sleep 500
    Goto _poll_loop_${_GSL_UID}
  _poll_timeout_${_GSL_UID}:
    DetailPrint "$(CLOSE_RETRY)"
    MessageBox MB_OK|MB_ICONSTOP "$(CLOSE_RETRY)" /SD IDOK
    SetErrorLevel 2
    Abort
  _lucern_stop_done_${_GSL_UID}:
  !undef _GSL_UID
!macroend

; Clean machine-reconstructable runtime/cache artifacts while preserving workspace\
; (including workspace\data\model_cache and workspace\data\users) by default.
!macro CleanUserRootCaches ROOT_DIR
  !define _CURC_UID ${__LINE__}
  IfFileExists "${ROOT_DIR}\*.*" 0 _skip_root_${_CURC_UID}
    RMDir /r "${ROOT_DIR}\runtimes"
    RMDir /r "${ROOT_DIR}\cache"
    RMDir /r "${ROOT_DIR}\crashDumps"
    RMDir /r "${ROOT_DIR}\GPUCache"
    RMDir /r "${ROOT_DIR}\Code Cache"
    RMDir /r "${ROOT_DIR}\Partitions\persist_deeptutor\Cache"
    RMDir /r "${ROOT_DIR}\Partitions\persist_deeptutor\Code Cache"
    ${If} $UnDeleteModelCache == "1"
      RMDir /r "${ROOT_DIR}\workspace\data\model_cache"
    ${EndIf}
    ${If} $UnDeleteLearningData == "1"
      ${If} $UnDeleteModelCache == "1"
        RMDir /r "${ROOT_DIR}\workspace"
      ${Else}
        ${If} ${FileExists} "${ROOT_DIR}\workspace\*.*"
          ClearErrors
          FindFirst $R3 $R4 "${ROOT_DIR}\workspace\*.*"
          ${IfNot} ${Errors}
            ${DoUntil} $R4 == ""
              ${If} $R4 != "."
              ${AndIf} $R4 != ".."
              ${AndIf} $R4 != "data"
                ${If} ${FileExists} "${ROOT_DIR}\workspace\$R4\*.*"
                  RMDir /r "${ROOT_DIR}\workspace\$R4"
                ${Else}
                  Delete "${ROOT_DIR}\workspace\$R4"
                ${EndIf}
              ${EndIf}
              FindNext $R3 $R4
            ${Loop}
            FindClose $R3
          ${EndIf}
        ${EndIf}
        ${If} ${FileExists} "${ROOT_DIR}\workspace\data\*.*"
          ClearErrors
          FindFirst $R3 $R4 "${ROOT_DIR}\workspace\data\*.*"
          ${IfNot} ${Errors}
            ${DoUntil} $R4 == ""
              ${If} $R4 != "."
              ${AndIf} $R4 != ".."
              ${AndIf} $R4 != "model_cache"
                ${If} ${FileExists} "${ROOT_DIR}\workspace\data\$R4\*.*"
                  RMDir /r "${ROOT_DIR}\workspace\data\$R4"
                ${Else}
                  Delete "${ROOT_DIR}\workspace\data\$R4"
                ${EndIf}
              ${EndIf}
              FindNext $R3 $R4
            ${Loop}
            FindClose $R3
          ${EndIf}
        ${EndIf}
        RMDir "${ROOT_DIR}\workspace\data"
        RMDir "${ROOT_DIR}\workspace"
      ${EndIf}
      RMDir /r "${ROOT_DIR}\backups"
      RMDir /r "${ROOT_DIR}\logs"
      RMDir /r "${ROOT_DIR}\vault"
      RMDir /r "${ROOT_DIR}\Partitions"
      Delete "${ROOT_DIR}\active.json"
      Delete "${ROOT_DIR}\upgrade.json"
      Delete "${ROOT_DIR}\window-bounds.json"
      RMDir "${ROOT_DIR}"
    ${EndIf}
  _skip_root_${_CURC_UID}:
  !undef _CURC_UID
!macroend

; The app's own files, never the whole folder: the user may have chosen a
; folder that holds other things. Learning data lives in
; %LOCALAPPDATA%\Lucern\workspace (or legacy Open DeepTutor) and survives upgrades/uninstalls.
!macro RemoveAppFiles
  RMDir /r "$INSTDIR\resources"
  RMDir /r "$INSTDIR\locales"
  Delete "$INSTDIR\${EXE}"
  Delete "$INSTDIR\d3dcompiler_47.dll"
  Delete "$INSTDIR\dxcompiler.dll"
  Delete "$INSTDIR\electron_wer.dll"
  Delete "$INSTDIR\ffmpeg.dll"
  Delete "$INSTDIR\vk_swiftshader.dll"
  Delete "$INSTDIR\vulkan-1.dll"
  Delete "$INSTDIR\chrome_100_percent.pak"
  Delete "$INSTDIR\chrome_200_percent.pak"
  Delete "$INSTDIR\resources.pak"
  Delete "$INSTDIR\snapshot_blob.bin"
  Delete "$INSTDIR\v8_context_snapshot.bin"
  Delete "$INSTDIR\icudtl.dat"
  Delete "$INSTDIR\vk_swiftshader_icd.json"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\NOTICE"
  Delete "$INSTDIR\THIRD_PARTY_NOTICES.md"
  Delete "$INSTDIR\LICENSES.chromium.html"
  Delete "$INSTDIR\version"
!macroend

; The build expands Payload only for shipped names. A fresh install refuses
; collisions, including in a non-empty directory chosen by the user.
!macro CheckEntry Entry
  IfFileExists "$StageDir\${Entry}" 0 install_failed
  ${If} $ExistingApp != "1"
    IfFileExists "$INSTDIR\${Entry}" install_failed
  ${EndIf}
!macroend

; Keep two LIFO journals. Push a name only AFTER a successful same-volume
; rename, so a locked entry can never cause an untouched file to be removed.
!macro BackupEntry Entry
  ${If} ${FileExists} "$INSTDIR\${Entry}"
    ClearErrors
    Rename "$INSTDIR\${Entry}" "$BackupDir\${Entry}"
    IfErrors rollback_old
    Push "${Entry}"
  ${EndIf}
!macroend

!macro PublishEntry Entry
  ClearErrors
  Rename "$StageDir\${Entry}" "$INSTDIR\${Entry}"
  IfErrors rollback_new
  Push "${Entry}"
!macroend

!macro CheckPayload Root Failure
  IfFileExists "${Root}\${EXE}" 0 ${Failure}
  IfFileExists "${Root}\resources\*.*" 0 ${Failure}
  IfFileExists "${Root}\resources\seed\runtime.json" 0 ${Failure}
  IfFileExists "${Root}\resources\runtime\*.*" 0 ${Failure}
!macroend

Function CleanupTransaction
  ${If} $TransactionDir != ""
    SetOutPath "$INSTDIR"
    RMDir /r "$StageDir"
    ${If} $RestoreFailed != "1"
      RMDir /r "$BackupDir"
      RMDir "$TransactionDir"
    ${EndIf}
    StrCpy $TransactionDir ""
  ${EndIf}
FunctionEnd

; NSIS may cancel File /r directly (e.g. disk full), before IfErrors.
Function .onInstFailed
  Call CleanupTransaction
FunctionEnd

Section
  StrCpy $FailStep "mutex"
  ; Avoid competing switch journals, including two silent update processes.
  System::Call 'kernel32::CreateMutexW(p 0, i 0, w "Local\Lucern-Install") p .r0 ?e'
  Pop $1
  StrCmp $0 0 install_failed
  StrCmp $1 183 install_failed
  StrCpy $FailStep "protect_workspace"
  GetFullPathName $0 "$INSTDIR"
  protect_workspace:
    StrCmp $0 "$LOCALAPPDATA\Lucern\workspace" install_failed
    StrCmp $0 "$LOCALAPPDATA\Open DeepTutor\workspace" install_failed
    StrCpy $1 $0
    ${GetParent} "$1" $0
    StrCmp $0 $1 install_failed
    StrCmp $0 "" 0 protect_workspace

  StrCpy $FailStep "stage_dir"
  ClearErrors
  SetOutPath "$INSTDIR"
  IfErrors install_failed
  GetTempFileName $0 "$INSTDIR"
  IfErrors install_failed
  Delete "$0"
  IfErrors install_failed
  StrCpy $TransactionDir "$0"
  StrCpy $StageDir "$TransactionDir\s"
  StrCpy $BackupDir "$TransactionDir\b"
  CreateDirectory "$BackupDir"
  IfErrors install_failed
  SetOutPath "$StageDir"
  IfErrors install_failed
  SetOverwrite on
  DetailPrint "Installing ${APP} v${VERSION}..."
  StrCpy $FailStep "extract_files"
  ClearErrors
  File /r "${SOURCE}\*"
  IfErrors install_failed
  SetOutPath "$INSTDIR"
  StrCpy $FailStep "check_payload_stage"
  !insertmacro CheckPayload "$StageDir" install_failed

  StrCpy $FailStep "check_existing"
  ReadRegStr $0 HKCU "${REG}" "InstallDir"
  ${If} $0 == "$INSTDIR"
  ${AndIf} ${FileExists} "$INSTDIR\${EXE}"
  ${AndIf} ${FileExists} "$INSTDIR\resources\seed\runtime.json"
    StrCpy $ExistingApp "1"
  ${Else}
    IfFileExists "$INSTDIR\Uninstall ${APP}.exe" install_failed
  ${EndIf}
  StrCpy $FailStep "check_entry"
  !insertmacro Payload CheckEntry
  StrCpy $FailStep "graceful_stop"
  !insertmacro GracefulStopLucern

  StrCpy $FailStep "backup_entry"
  Push ""
  !insertmacro Payload BackupEntry
  !insertmacro BackupEntry "Uninstall ${APP}.exe"
  StrCpy $FailStep "publish_entry"
  Push ""
  !insertmacro Payload PublishEntry
  StrCpy $FailStep "check_payload_inst"
  !insertmacro CheckPayload "$INSTDIR" rollback_new
  StrCpy $FailStep "write_uninstaller"
  ClearErrors
  WriteUninstaller "$StageDir\Uninstall ${APP}.exe"
  IfErrors rollback_new
  StrCpy $FailStep "publish_uninstaller"
  !insertmacro PublishEntry "Uninstall ${APP}.exe"
  StrCpy $FailStep "shortcuts_and_reg"
  ClearErrors
  CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\${EXE}"
  CreateShortcut "$DESKTOP\${APP}.lnk" "$INSTDIR\${EXE}"
  WriteRegStr HKCU "${REG}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayName" "Lucern for Windows"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL}" "Publisher" "Lucern Project"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayIcon" "$INSTDIR\${EXE}"
  WriteRegStr HKCU "${UNINSTALL}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL}" "UninstallString" '"$INSTDIR\Uninstall ${APP}.exe"'
  WriteRegDWORD HKCU "${UNINSTALL}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL}" "NoRepair" 1
  ; No-UAC user-scoped URI scheme registration (HKCU\Software\Classes\lucern)
  WriteRegStr HKCU "Software\Classes\lucern" "" "URL:Lucern Protocol"
  WriteRegStr HKCU "Software\Classes\lucern" "URL Protocol" ""
  WriteRegStr HKCU "Software\Classes\lucern\DefaultIcon" "" "$INSTDIR\${EXE},0"
  WriteRegStr HKCU "Software\Classes\lucern\shell\open\command" "" '"$INSTDIR\${EXE}" "%1"'
  IfErrors rollback_new
  ; Both journals are now committed. Discard their in-memory entries.
  discard_new:
    Pop $0
    StrCmp $0 "" 0 discard_new
  discard_old:
    Pop $0
    StrCmp $0 "" 0 discard_old
  ; Clear any stale hot-switch staging pointer so the newly installed version boots directly.
  Delete "$LOCALAPPDATA\${APP}\staging-runtime.json"
  ; Launch the newly committed app before deleting tens of thousands of old
  ; backup files in $BackupDir so in-app updates reopen without a 40-60s pause.
  Call LaunchAutostartIfRequested
  Call CleanupTransaction
  Goto installed

  rollback_new:
    Pop $0
    StrCmp $0 "" rollback_old
    ClearErrors
    Rename "$INSTDIR\$0" "$StageDir\$0"
    IfErrors 0 rollback_new
    StrCpy $RestoreFailed "1"
    Goto rollback_new
  rollback_old:
    Pop $0
    StrCmp $0 "" install_failed
    ClearErrors
    Rename "$BackupDir\$0" "$INSTDIR\$0"
    IfErrors 0 rollback_old
    StrCpy $RestoreFailed "1"
    Goto rollback_old
  install_failed:
    Call CleanupTransaction
    FileOpen $0 "$TEMP\lucern-install-error.txt" w
    IfErrors _skip_fail_log
      FileWrite $0 "$FailStep|$INSTDIR"
      FileClose $0
    _skip_fail_log:
    ${If} $RestoreFailed == "1"
      DetailPrint "$(RESTORE_FAILED)"
      MessageBox MB_OK|MB_ICONSTOP "$(RESTORE_FAILED)" /SD IDOK
    ${Else}
      DetailPrint "$(INSTALL_FAILED)"
      MessageBox MB_OK|MB_ICONSTOP "$(INSTALL_FAILED)" /SD IDOK
    ${EndIf}
    SetErrorLevel 2
    Abort
  installed:
SectionEnd

; Plan 1 in-app fallback: relaunch Lucern after `/S /AUTOSTART` or `/UPDATE /AUTOSTART`
; if not already launched right before backup cleanup. Regular `/S` installs (CI smoke)
; without `/AUTOSTART` stay headless.
Function .onInstSuccess
  ${If} $AutoStartLaunched == "1"
    Goto _autostart_done
  ${EndIf}
  IfSilent 0 _autostart_done
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/AUTOSTART" $R1
  IfErrors _autostart_done
  Exec '"$INSTDIR\${EXE}"'
_autostart_done:
FunctionEnd

Section "Uninstall"
  !insertmacro GracefulStopLucern
  !insertmacro RemoveAppFiles
  Delete "$INSTDIR\Uninstall ${APP}.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\${APP}.lnk"
  Delete "$DESKTOP\${APP}.lnk"
  DeleteRegKey HKCU "Software\Classes\lucern"
  DeleteRegKey HKCU "${UNINSTALL}"
  DeleteRegKey HKCU "${REG}"
  ; Layered uninstall cleanup: purge reconstructable runtimes/caches, preserve workspace\ by default.
  !insertmacro CleanUserRootCaches "$LOCALAPPDATA\Lucern"
  IfFileExists "$LOCALAPPDATA\Open DeepTutor\active.json" 0 _skip_legacy_odt
    !insertmacro CleanUserRootCaches "$LOCALAPPDATA\Open DeepTutor"
  _skip_legacy_odt:
  IfFileExists "$LOCALAPPDATA\TARN\active.json" 0 _skip_legacy_tarn
    !insertmacro CleanUserRootCaches "$LOCALAPPDATA\TARN"
  _skip_legacy_tarn:
SectionEnd
