'
' Double-click to silently start auto_collect.py (background, no console window).
' Self-contained: script path derived from this file's own location;
' Python auto-detected (skips the WindowsApps stub).
' Prerequisite: run start_edge_cdp.bat and log in to BOSS manually first.
' Guard: won't start a second copy if one is already running.
'
Option Explicit
Dim HERE, PYTHON, SCRIPT, cmd, wmi, procs, p, cmdline, running
Dim shell, pyCandidates, i, candidate, probe, uname

HERE = Left(WScript.ScriptFullName, InStrRev(WScript.ScriptFullName, "\"))
SCRIPT = HERE & "auto_collect.py"

' --- find a real python.exe (skip WindowsApps stub) ---
Set shell = CreateObject("WScript.Shell")
uname = CreateObject("WScript.Network").UserName
PYTHON = ""
pyCandidates = Array( _
  "py -3", _
  "C:\Users\" & uname & "\.conda\envs\py12\python.exe", _
  "python" _
)
For i = 0 To UBound(pyCandidates)
  candidate = pyCandidates(i)
  probe = 1
  On Error Resume Next
  If InStr(candidate, "\") > 0 Then
    probe = shell.Run("""" & candidate & """ -c ""print(1)""", 0, True)
  Else
    probe = shell.Run(candidate & " -c ""print(1)""", 0, True)
  End If
  On Error GoTo 0
  If probe = 0 Then
    PYTHON = candidate
    Exit For
  End If
Next

If PYTHON = "" Then
  MsgBox "No working Python found." & vbCrLf & vbCrLf & _
         "Install Python 3, or edit the PYTHON line in this file.", 48, "BOSS collector"
  WScript.Quit
End If

' --- guard: skip if already running ---
running = False
Set wmi = GetObject("winmgmts:\\.\root\cimv2")
Set procs = wmi.ExecQuery("Select CommandLine from Win32_Process Where Name = 'python.exe'")
For Each p In procs
  cmdline = p.CommandLine
  If Not IsNull(cmdline) Then
    If InStr(cmdline, "auto_collect.py") > 0 Then
      running = True
      Exit For
    End If
  End If
Next

If running Then
  MsgBox "Auto collector is already running. No duplicate started.", 64, "BOSS collector"
  WScript.Quit
End If

' --- launch hidden ---
If InStr(PYTHON, "\") > 0 Then
  cmd = """" & PYTHON & """ """ & SCRIPT & """ --interval 0.3"
Else
  cmd = PYTHON & " """ & SCRIPT & """ --interval 0.3"
End If
shell.Run cmd, 0, False
MsgBox "Auto collector started in background." & vbCrLf & vbCrLf & _
       "Now browse BOSS normally - switching city, filtering, scrolling," & vbCrLf & _
       "opening jobs are all recorded automatically. No further action needed.", 64, "BOSS collector"
