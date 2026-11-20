' TATU'AI LENS NEXT - inicia o Start-LensNext.ps1 sem abrir nenhuma janela de terminal.
' Alvo do atalho "LENS_NEXT" da Area de Trabalho.
Option Explicit
Dim shell, fso, here, script, command, trace, ts
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
script = fso.BuildPath(here, "Start-LensNext.ps1")

On Error Resume Next
Set ts = fso.OpenTextFile(fso.BuildPath(here, "ultima-execucao.log"), 8, True)
ts.WriteLine Now & "  vbs iniciado; script=" & script
ts.Close
On Error GoTo 0

If Not fso.FileExists(script) Then
    MsgBox "Inicializador nao encontrado:" & vbCrLf & script, vbCritical, "LENS NEXT"
    WScript.Quit 1
End If
command = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & script & """"
shell.Run command, 0, False
