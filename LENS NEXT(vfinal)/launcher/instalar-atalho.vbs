' TATU'AI LENS NEXT - cria (ou recria) o atalho oficial "LENS_NEXT" na Area de Trabalho.
' Execute com um duplo clique. Pode repetir quantas vezes quiser: nunca duplica o atalho.
Option Explicit

Dim shell, fso, here, projectRoot, desktop, linkPath, target, ps1Path, iconPath, link
Dim removidos, candidatos, c

Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

here = fso.GetParentFolderName(WScript.ScriptFullName)
projectRoot = fso.GetParentFolderName(here)
ps1Path = fso.BuildPath(here, "Start-LensNext.ps1")
iconPath = fso.BuildPath(here, "lens-next.ico")
desktop = shell.SpecialFolders("Desktop")
target = fso.BuildPath(shell.ExpandEnvironmentStrings("%WINDIR%"), "System32\WindowsPowerShell\v1.0\powershell.exe")

If Not fso.FileExists(ps1Path) Then
    MsgBox "Inicializador nao encontrado:" & vbCrLf & ps1Path, vbCritical, "LENS NEXT"
    WScript.Quit 1
End If

' (7) nunca duplicar: remove qualquer atalho LENS_NEXT anterior
removidos = 0
candidatos = Array(fso.BuildPath(desktop, "LENS_NEXT.lnk"), _
                   fso.BuildPath(shell.ExpandEnvironmentStrings("%USERPROFILE%\Desktop"), "LENS_NEXT.lnk"))
For Each c In candidatos
    If fso.FileExists(c) Then
        On Error Resume Next
        fso.DeleteFile c, True
        If Err.Number = 0 Then removidos = removidos + 1
        Err.Clear
        On Error GoTo 0
    End If
Next

linkPath = fso.BuildPath(desktop, "LENS_NEXT.lnk")
Set link = shell.CreateShortcut(linkPath)
link.TargetPath = target
link.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & ps1Path & """"
link.WorkingDirectory = projectRoot
link.Description = "TATU'AI LENS NEXT - inicializador oficial"
link.WindowStyle = 7
If fso.FileExists(iconPath) Then link.IconLocation = iconPath & ",0"
link.Save

If fso.FileExists(linkPath) Then
    MsgBox "Atalho LENS_NEXT criado na Area de Trabalho." & vbCrLf & vbCrLf & _
           "Local: " & linkPath & vbCrLf & _
           "Abre:  " & projectRoot & vbCrLf & _
           "Atalhos antigos removidos: " & removidos, vbInformation, "LENS NEXT"
Else
    MsgBox "Nao foi possivel criar o atalho em:" & vbCrLf & linkPath, vbCritical, "LENS NEXT"
    WScript.Quit 1
End If
