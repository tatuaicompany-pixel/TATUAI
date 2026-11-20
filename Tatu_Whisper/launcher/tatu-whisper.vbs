' Runs the PowerShell launcher without a console window. Argument "stop" ends what the launcher started.
Dim fso, here, mode
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
mode = ""
If WScript.Arguments.Count > 0 Then
  If LCase(WScript.Arguments(0)) = "stop" Then mode = " -Stop"
End If
CreateObject("WScript.Shell").Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & here & "\Start-TatuWhisper.ps1""" & mode, 0, False
