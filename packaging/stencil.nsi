Unicode true
Name "LC Stencil Studio 0.10.4 Preview"
OutFile "..\release\LCStencilStudio-0.10.4-preview-Setup-x64.exe"
InstallDir "$LOCALAPPDATA\Programs\LC Stencil Studio"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
ShowUninstDetails show
!include "MUI2.nsh"
!define MUI_ICON "..\src\resources\stencil.ico"
!define MUI_UNICON "..\src\resources\stencil.ico"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Italian"
Section "LC Stencil Studio"
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File /r "..\dist\LCStencilStudio\*.*"
  CreateDirectory "$SMPROGRAMS\LC Stencil Studio"
  CreateShortCut "$SMPROGRAMS\LC Stencil Studio\LC Stencil Studio.lnk" "$INSTDIR\LCStencilStudio.exe"
  CreateShortCut "$DESKTOP\LC Stencil Studio.lnk" "$INSTDIR\LCStencilStudio.exe"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LCStencilStudio" "DisplayName" "LC Stencil Studio"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LCStencilStudio" "DisplayVersion" "0.10.4-preview"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LCStencilStudio" "Publisher" "EF Solution"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LCStencilStudio" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LCStencilStudio" "DisplayIcon" "$INSTDIR\LCStencilStudio.exe"
SectionEnd
Section "Uninstall"
  SetShellVarContext current
  Delete "$SMPROGRAMS\LC Stencil Studio\LC Stencil Studio.lnk"
  Delete "$DESKTOP\LC Stencil Studio.lnk"
  RMDir "$SMPROGRAMS\LC Stencil Studio"
  Delete "$INSTDIR\LCStencilStudio.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir /r "$INSTDIR\_internal"
  RMDir /r "$INSTDIR\third-party"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LCStencilStudio"
SectionEnd
