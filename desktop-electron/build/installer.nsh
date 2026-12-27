!macro customCheckAppRunning
  nsExec::Exec `"$CmdPath" /C tasklist /FI "IMAGENAME eq ${APP_EXECUTABLE_FILENAME}" /FO CSV /NH | "$SYSDIR\findstr.exe" /B /I /C:"\"${APP_EXECUTABLE_FILENAME}\""`
  Pop $R0
  ${if} $R0 == 0
    ${if} ${isUpdated}
      Sleep 500
      Goto _customDoStop
    ${endIf}
    MessageBox MB_OKCANCEL|MB_ICONEXCLAMATION "$(appRunning)" /SD IDOK IDOK _customDoStop
    Quit

    _customDoStop:
    DetailPrint "$(appClosing)"
    ; 直接按进程名强制结束主程序（不带 /T），避免旧版 1.0.0 触发 will-quit 中的 taskkill /T 误杀当前升级包
    nsExec::Exec `"$CmdPath" /C taskkill /F /IM "${APP_EXECUTABLE_FILENAME}"`
    Pop $0
    ; 精准结束安装目录下的嵌入式 Python Sidecar（不杀子进程树，避免误杀升级包）
    nsExec::Exec `"$PowerShellPath" -NoProfile -NonInteractive -C "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $$_.ExecutablePath -and $$_.ExecutablePath.StartsWith('$INSTDIR', 'CurrentCultureIgnoreCase') } | ForEach-Object { Stop-Process -Id $$_.ProcessId -Force -ErrorAction SilentlyContinue }"`
    Pop $0
    Sleep 600
  ${endIf}
!macroend
