Unicode true
Name "Bethel View"
OutFile "${SETUP_OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Bethel View"
InstallDirRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BethelView" "InstallLocation"
RequestExecutionLevel user
Icon "church-view.ico"
UninstallIcon "church-view.ico"
SetCompressor /SOLID lzma

!include "LogicLib.nsh"
!include "x64.nsh"
!include "MUI2.nsh"

!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
    ${IfNot} ${RunningX64}
        MessageBox MB_ICONSTOP "Bethel View requires 64-bit Windows."
        Abort
    ${EndIf}
    SetRegView 64
    ReadRegStr $0 HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BethelView" "InstallLocation"
    ${If} $0 != ""
        StrCpy $INSTDIR $0
    ${EndIf}
FunctionEnd

Section "Bethel View"
    SetShellVarContext current
    SetOutPath "$INSTDIR"
    File /r /x "media" "${PAYLOAD}\*"
    SetOutPath "$INSTDIR\runtime\media"
    SetOverwrite off
    File /nonfatal /r "${PAYLOAD}\runtime\media\*"
    SetOverwrite on
    SetOutPath "$INSTDIR"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortCut "$SMPROGRAMS\Bethel View.lnk" "$INSTDIR\Church View.exe" "" "$INSTDIR\Church View.exe"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BethelView" "DisplayName" "Bethel View"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BethelView" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BethelView" "DisplayIcon" "$INSTDIR\Church View.exe"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BethelView" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BethelView" "NoModify" 1
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BethelView" "NoRepair" 1
SectionEnd

Section "Uninstall"
    SetShellVarContext current
    SetRegView 64
    Delete "$SMPROGRAMS\Bethel View.lnk"
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\BethelView"
    !include "${UNINSTALL_FILES}"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
SectionEnd
