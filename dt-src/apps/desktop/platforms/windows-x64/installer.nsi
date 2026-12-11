; Lucern · 澄灯 for Windows installer. Built by package.mjs, which defines
; SOURCE (packaged app folder), OUTFILE, ICON, VERSION and FILEVERSION.
; Installs for the current user only, so no administrator prompt.

Unicode true
!include "MUI2.nsh"
!include "nsDialogs.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"

!define APP "Lucern"
!define EXE "Lucern.exe"
!define REG "Software\Lucern"
!define UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\Lucern"

Name "${APP}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\${APP}"
InstallDirRegKey HKCU "${REG}" "InstallDir"
RequestExecutionLevel user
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
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
UninstPage custom un.DataCleanupPage un.DataCleanupPageLeave
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "SimpChinese"

LangString FORCE_STOP_PROMPT ${LANG_ENGLISH} "Lucern is still saving data in the background or not responding. Force close it to continue?"
LangString FORCE_STOP_PROMPT ${LANG_SIMPCHINESE} "Lucern 仍在后台保存数据或无响应，是否强制关闭以继续？"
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
    nsExec::ExecToLog '"$INSTDIR\${EXE}" --quit-if-running'
    Pop $0
    ; Determine whether running desktop runtime declares supports_quit_flag: true
    StrCpy $R1 96 ; 96 * 500ms = 48s (covers main.mjs safetyExit 44s)
    IfFileExists "$LOCALAPPDATA\Lucern\workspace\data\user\.runtime\desktop-runtime.json" _check_flag_${_GSL_UID}
    IfFileExists "$LOCALAPPDATA\Open DeepTutor\workspace\data\user\.runtime\desktop-runtime.json" _check_flag_legacy_${_GSL_UID}
    ; Pre-A2 or already stopped: short 5s poll window (10 * 500ms)
    StrCpy $R1 10
    Goto _poll_lock_${_GSL_UID}
  _check_flag_${_GSL_UID}:
    StrCpy $R1 96
    Goto _poll_lock_${_GSL_UID}
  _check_flag_legacy_${_GSL_UID}:
    StrCpy $R1 96
  _poll_lock_${_GSL_UID}:
    StrCpy $R0 0
  _poll_loop_${_GSL_UID}:
    ClearErrors
    FileOpen $R2 "$INSTDIR\${EXE}" a
    IfErrors _still_locked_${_GSL_UID}
    FileClose $R2
    Goto _lucern_stop_done_${_GSL_UID}
  _still_locked_${_GSL_UID}:
    IntOp $R0 $R0 + 1
    IntCmp $R0 $R1 _poll_timeout_${_GSL_UID} 0 _poll_timeout_${_GSL_UID}
    Sleep 500
    Goto _poll_loop_${_GSL_UID}
  _poll_timeout_${_GSL_UID}:
    IfSilent _force_kill_${_GSL_UID}
    MessageBox MB_YESNO|MB_ICONEXCLAMATION $(FORCE_STOP_PROMPT) IDYES _force_kill_${_GSL_UID}
    Abort
  _force_kill_${_GSL_UID}:
    nsExec::ExecToLog '"$SYSDIR\taskkill.exe" /IM "${EXE}" /T /F'
    Pop $0
    Sleep 3000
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

Section
  SetOutPath "$INSTDIR"
  ; Gracefully stop any running or tray-minimized instance before replacing files.
  !insertmacro GracefulStopLucern
  ; Replaces the previous version, including its bundled core.
  SetDetailsPrint textonly
  DetailPrint "Preparing installation directory..."
  SetDetailsPrint none
  !insertmacro RemoveAppFiles
  SetDetailsPrint both
  DetailPrint "Installing ${APP} v${VERSION}..."
  File /r "${SOURCE}\*"
  WriteUninstaller "$INSTDIR\Uninstall ${APP}.exe"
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
SectionEnd

; Plan 1 in-app silent fallback: when invoked as `Setup.exe /S /AUTOSTART`,
; relaunch Lucern automatically right after silent replacement completes.
; Regular `/S` installs (e.g. CI smoke tests) without `/AUTOSTART` stay headless.
Function .onInstSuccess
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
