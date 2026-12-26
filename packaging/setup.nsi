Unicode true
Target amd64-unicode
RequestExecutionLevel user
Name "TraceLens 2.0"
Caption "Install TraceLens 2.0"
Icon "TraceLens/packaging/TraceLens.ico"
UninstallIcon "TraceLens/packaging/TraceLens.ico"
OutFile "TraceLens_Setup_2.0.exe"
InstallDir "$LOCALAPPDATA\Programs\TraceLens 2.0"
SetCompressor /SOLID lzma
SetCompressorDictSize 24
VIProductVersion "2.0.0.0"
VIAddVersionKey "ProductName" "TraceLens"
VIAddVersionKey "FileDescription" "TraceLens personal activity monitor"
VIAddVersionKey "FileVersion" "2.0.0"
VIAddVersionKey "LegalCopyright" "TraceLens contributors"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\TraceLens2"
Page components
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles
AutoCloseWindow true
ComponentText "Install TraceLens for your account. Monitoring starts when you open the app. Session history stays on this PC." "Options" "Install to $LOCALAPPDATA\Programs\TraceLens 2.0"
Function .onInit
  IfFileExists "$INSTDIR\*.*" 0 available
    MessageBox MB_OK|MB_ICONEXCLAMATION "The TraceLens 2.0 folder already exists. Close the app and uninstall the existing version before installing again." /SD IDOK
    Abort
  available:
FunctionEnd
Section "TraceLens and private Python runtime (required)"
  SectionIn RO
  SetOutPath "$INSTDIR"
  SetOverwrite off
  File /r "build/product/*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\TraceLens 2.0.lnk" "$INSTDIR\runtime\pythonw.exe" '-B "$INSTDIR\desktop.py"' "$INSTDIR\TraceLens.ico"
  WriteRegStr HKCU "${KEY}" "DisplayName" "TraceLens 2.0"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "2.0.0"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\TraceLens.ico"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
SectionEnd
Section "Create desktop shortcut"
  CreateShortcut "$DESKTOP\TraceLens 2.0.lnk" "$INSTDIR\runtime\pythonw.exe" '-B "$INSTDIR\desktop.py"' "$INSTDIR\TraceLens.ico"
SectionEnd
Section "Open TraceLens after installation"
  IfSilent done
    Exec '"$INSTDIR\runtime\pythonw.exe" -B "$INSTDIR\desktop.py"'
  done:
SectionEnd
Section "Uninstall"
  IfFileExists "$INSTDIR\runtime\python314.dll" 0 begin
  ClearErrors
  Rename "$INSTDIR\runtime\python314.dll" "$INSTDIR\runtime\python314.dll.tmp"
  IfErrors running
  Rename "$INSTDIR\runtime\python314.dll.tmp" "$INSTDIR\runtime\python314.dll"
  Goto begin
  running:
    MessageBox MB_OK|MB_ICONEXCLAMATION "Close TraceLens and try again." /SD IDOK
    Abort
  begin:
  !include "build/product.nsh"
  Delete "$DESKTOP\TraceLens 2.0.lnk"
  Delete "$SMPROGRAMS\TraceLens 2.0.lnk"
  DeleteRegKey HKCU "${KEY}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
