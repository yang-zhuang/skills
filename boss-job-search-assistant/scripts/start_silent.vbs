'
' Double-click to silently start recorder.py (background, no console window).
' Self-contained: script/output paths derived from this file's own location;
' Python auto-detected (skips the WindowsApps stub).
' OUTDIR uses a timestamp so each session gets its own archive folder.
'
Option Explicit
Dim HERE, ROOT, PYTHON, SCRIPT, OUTDIR, ARGS, cmd
Dim shell, pyCandidates, i, candidate, probe, uname, stamp

HERE = Left(WScript.ScriptFullName, InStrRev(WScript.ScriptFullName, "\"))
ROOT = Left(HERE, InStrRev(HERE, "\") - 1)
SCRIPT = HERE & "recorder.py"

' timestamp YYYYMMDD_HHMM
stamp = Year(Now) & Right("0" & Month(Now), 2) & Right("0" & Day(Now), 2) & _
        "_" & Right("0" & Hour(Now), 2) & Right("0" & Minute(Now), 2)
OUTDIR = ROOT & "\outputs\" & stamp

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
         "Install Python 3, or edit the PYTHON line in this file.", 48, "BOSS recorder"
  WScript.Quit
End If

ARGS = """" & OUTDIR & """ --idle 2 --gap 3 --window --self-test"
If InStr(PYTHON, "\") > 0 Then
  cmd = """" & PYTHON & """ """ & SCRIPT & """ " & ARGS
Else
  cmd = PYTHON & " """ & SCRIPT & """ " & ARGS
End If
shell.Run cmd, 0, False
