' Start the owned monitor with the caller token; isolate the SimLab environment.
Option Explicit
Dim args, shell, environment, command, code, launchError, launchMessage, fso, output
Dim altairHome, hwRoot, entries, entry, cleanPath, normalized
Set args = WScript.Arguments
If args.Count <> 5 Then WScript.Quit 2
Function Quote(value)
    If InStr(value, Chr(34)) > 0 Or InStr(value, vbCr) > 0 Or InStr(value, vbLf) > 0 Then WScript.Quit 3
    Quote = Chr(34) & value & Chr(34)
End Function
Function UnderRoot(value, root)
    If root = "" Then
        UnderRoot = False
    Else
        UnderRoot = (value = root Or Left(value, Len(root) + 1) = root & "\")
    End If
End Function
command = Quote(args(0)) & " -NoProfile -NonInteractive -ExecutionPolicy Bypass -File " & _
          Quote(args(1)) & " -JobDir " & Quote(args(2)) & " -BatchFile " & _
          Quote(args(3)) & " -TimeoutSeconds " & args(4)
Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = args(2)
Set environment = shell.Environment("PROCESS")
altairHome = LCase(Replace(environment("ALTAIR_HOME"), "/", "\"))
hwRoot = LCase(Replace(environment("HW_ROOTDIR"), "/", "\"))
entries = Split(environment("PATH"), ";")
cleanPath = ""
For Each entry In entries
    normalized = LCase(Replace(Trim(entry), "/", "\"))
    If Not UnderRoot(normalized, altairHome) And Not UnderRoot(normalized, hwRoot) Then
        If cleanPath <> "" Then cleanPath = cleanPath & ";"
        cleanPath = cleanPath & entry
    End If
Next
environment("PATH") = cleanPath
environment.Remove "ALTAIR_HOME"
environment.Remove "HW_ROOTDIR"
environment.Remove "TCL_LIBRARY"
environment.Remove "STS_INIT_DONE"
environment.Remove "PYTHONHOME"
environment.Remove "PYTHONPATH"
environment("VP_SCRATCH_DIR") = args(2)
environment("STS_PROJECT_LOC") = args(2)
On Error Resume Next
code = shell.Run(command, 0, False)
launchError = Err.Number
launchMessage = Err.Description
On Error GoTo 0
Set fso = CreateObject("Scripting.FileSystemObject")
Set output = fso.CreateTextFile(fso.BuildPath(args(2), "runner_launch.txt"), True)
output.WriteLine "method=WScript.Shell.Run"
output.WriteLine "code=" & code
output.WriteLine "error=" & launchError
output.WriteLine "message=" & launchMessage
output.Close
If launchError <> 0 Then WScript.Quit 1
If code <> 0 Then WScript.Quit code
WScript.Echo "Owned monitor launched"
