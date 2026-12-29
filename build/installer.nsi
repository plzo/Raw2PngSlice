Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"

!ifndef APP_VERSION
  !error "Run build/package.py installer."
!endif
!define APP_NAME "RAW转PNG切片工具"
!define APP_KEY "Software\Raw2PngSlice"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Raw2PngSlice"
Name "${APP_NAME} ${APP_VERSION}"
OutFile "${OUTPUT_EXE}"
InstallDir "D:\yang.xie\software\${APP_NAME}"
RequestExecutionLevel user
ManifestDPIAware true
SetCompressor /SOLID lzma
BrandingText "RAW → PNG · 体数据切片工作台"
ShowInstDetails show
ShowUninstDetails show
VIProductVersion "${APP_VERSION}.0"
VIAddVersionKey /LANG=2052 "ProductName" "${APP_NAME}"
VIAddVersionKey /LANG=2052 "FileDescription" "${APP_NAME} 安装程序"
VIAddVersionKey /LANG=2052 "FileVersion" "${APP_VERSION}"
VIAddVersionKey /LANG=2052 "LegalCopyright" "RAW2PngSlice contributors"
!define MUI_ICON "${PROJECT_ROOT}\assets\app.ico"
!define MUI_UNICON "${PROJECT_ROOT}\assets\app.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP_NAME}.exe"
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Var RegistryKey
Var UninstallKey
Var TestMode

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "本程序仅支持 Windows x64。"
    Abort
  ${EndIf}
  SetRegView 64
  SetShellVarContext current
  StrCpy $RegistryKey "${APP_KEY}"
  StrCpy $UninstallKey "${UNINSTALL_KEY}"
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/TESTMODE" $1
  ${IfNot} ${Errors}
    StrCpy $TestMode "1"
    StrCpy $RegistryKey "Software\Raw2PngSlice-PackagingTest"
    StrCpy $UninstallKey "Software\Raw2PngSlice-PackagingTest\Uninstall"
  ${EndIf}
  ReadRegStr $0 HKCU $RegistryKey "InstallDir"
  ${If} $0 != ""
    StrCpy $INSTDIR $0
  ${EndIf}
  ; NSIS /D= remains available for a user-selected location and isolated tests.
FunctionEnd

Section "安装程序" SEC_MAIN
  SetOutPath "$INSTDIR"
  ClearErrors
  File /r "${PAYLOAD}\*"
  ${If} ${Errors}
    MessageBox MB_ICONSTOP "无法写入程序文件。请关闭正在运行的切片工具，并确认目标目录可写后重试。" /SD IDOK
    SetErrorLevel 1
    Abort
  ${EndIf}
  WriteUninstaller "$INSTDIR\卸载.exe"
  WriteRegStr HKCU $RegistryKey "InstallDir" "$INSTDIR"
  WriteRegStr HKCU $RegistryKey "Version" "${APP_VERSION}"
  WriteRegStr HKCU $UninstallKey "DisplayName" "${APP_NAME}"
  WriteRegStr HKCU $UninstallKey "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU $UninstallKey "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU $UninstallKey "DisplayIcon" "$INSTDIR\${APP_NAME}.exe"
  WriteRegStr HKCU $UninstallKey "UninstallString" '$\"$INSTDIR\卸载.exe$\"'
  WriteRegDWORD HKCU $UninstallKey "NoModify" 1
  WriteRegDWORD HKCU $UninstallKey "NoRepair" 1
  ${If} $TestMode == "1"
    CreateDirectory "$INSTDIR\测试快捷方式"
    CreateShortCut "$INSTDIR\测试快捷方式\${APP_NAME}.lnk" "$INSTDIR\${APP_NAME}.exe"
  ${Else}
    CreateDirectory "$SMPROGRAMS\${APP_NAME}"
    CreateShortCut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_NAME}.exe"
    CreateShortCut "$SMPROGRAMS\${APP_NAME}\卸载.lnk" "$INSTDIR\卸载.exe"
    CreateShortCut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_NAME}.exe"
  ${EndIf}
SectionEnd

Function un.onInit
  SetRegView 64
  SetShellVarContext current
  StrCpy $RegistryKey "${APP_KEY}"
  StrCpy $UninstallKey "${UNINSTALL_KEY}"
  ReadRegStr $0 HKCU "Software\Raw2PngSlice-PackagingTest" "InstallDir"
  ${If} $0 == $INSTDIR
    StrCpy $TestMode "1"
    StrCpy $RegistryKey "Software\Raw2PngSlice-PackagingTest"
    StrCpy $UninstallKey "Software\Raw2PngSlice-PackagingTest\Uninstall"
  ${EndIf}
FunctionEnd

Section "Uninstall"
  ; Explicit owned files only: never recursively delete a directory with user data.
  !include "${DELETE_INCLUDE}"
  Delete "$INSTDIR\卸载.exe"
  ${If} $TestMode == "1"
    Delete "$INSTDIR\测试快捷方式\${APP_NAME}.lnk"
    RMDir "$INSTDIR\测试快捷方式"
  ${Else}
    Delete "$DESKTOP\${APP_NAME}.lnk"
    Delete "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk"
    Delete "$SMPROGRAMS\${APP_NAME}\卸载.lnk"
    RMDir "$SMPROGRAMS\${APP_NAME}"
  ${EndIf}
  DeleteRegKey HKCU $UninstallKey
  DeleteRegKey HKCU $RegistryKey
  RMDir "$INSTDIR"
SectionEnd
