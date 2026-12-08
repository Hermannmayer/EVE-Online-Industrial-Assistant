param([string]$OutDir, [string]$Page = 'plans')
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public class Win32 {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern int GetWindowTextLength(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr hWnd, StringBuilder s, int n);
}
'@
$env:EVE_DATA_DIR = 'C:/Users/Nightwatchman/Desktop/EVE-Online-Industrial-Assistant'
$env:DOTNET_ROOT = 'C:/Users/Nightwatchman/AppData/Local/Microsoft/dotnet-eve'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
Get-Process EveMerchant -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 1500
$exe = 'C:/Users/Nightwatchman/Desktop/EVE-Online-Industrial-Assistant/.agents/worktrees/dsh-53fb7ece-3e08/src/Eve.Desktop/bin/Debug/net11.0/EveMerchant.exe'
$ps = Start-Process -FilePath $exe -PassThru
$targetPid = [uint32]$ps.Id
Write-Output ('pid=' + $targetPid)
Start-Sleep -Seconds 9
$script:found = [IntPtr]::Zero
$script:bestArea = 0
$script:foundTitle = ''
$cb = [Win32+EnumWindowsProc]{
  param($hWnd, $lParam)
  $wpid = [uint32]0
  [void][Win32]::GetWindowThreadProcessId($hWnd, [ref]$wpid)
  if ($wpid -eq $targetPid -and [Win32]::IsWindowVisible($hWnd)) {
    $el = [System.Windows.Automation.AutomationElement]::FromHandle($hWnd)
    if ($el) {
      $r = $el.Current.BoundingRectangle
      $area = $r.Width * $r.Height
      if ($area -gt $script:bestArea -and $r.Width -gt 400) {
        $script:bestArea = $area; $script:found = $hWnd; $script:foundTitle = $el.Current.Name
      }
    }
  }
  return $true
}
[void][Win32]::EnumWindows($cb, [IntPtr]::Zero)
if ($script:found -eq [IntPtr]::Zero) { Write-Output 'ERROR: 未找到窗口'; $ps.Kill(); exit 1 }
Write-Output ('hwnd=' + $script:found + ' title=' + $script:foundTitle)
$win = [System.Windows.Automation.AutomationElement]::FromHandle($script:found)
Start-Sleep -Seconds 2
$listCond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::ListItem)
$nav = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants, $listCond)
for ($i = 0; $i -lt $nav.Count; $i++) { if ($nav.Item($i).Current.Name -like ('*Key = ' + $Page + '*')) { $nav.Item($i).GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select(); break } }
Start-Sleep -Seconds 3
$rect = $win.Current.BoundingRectangle
Write-Output ('rect=' + [int]$rect.Width + 'x' + [int]$rect.Height)
$bmp = New-Object System.Drawing.Bitmap([int]$rect.Width, [int]$rect.Height)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen([int]$rect.X, [int]$rect.Y, 0, 0, $bmp.Size)
$bmp.Save((Join-Path $OutDir ($Page + '.png')), [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
Write-Output 'saved'
$ps.Kill()