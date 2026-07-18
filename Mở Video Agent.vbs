Option Explicit

' Double-click this file to open the application without a command window.
Dim shell, files, root, pythonw, launcher, command
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")

root = files.GetParentFolderName(WScript.ScriptFullName)
' Prefer the user's Python installation: this is where Video Agent's PySide6
' dependencies are installed.  The bundled runtime is only a fallback.
pythonw = "C:\Users\Admin\AppData\Local\Programs\Python\Python312\pythonw.exe"
If Not files.FileExists(pythonw) Then
    pythonw = "C:\Users\Admin\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\pythonw.exe"
End If
launcher = root & "\launch_gui.pyw"

If Not files.FileExists(launcher) Then
    MsgBox "Không tìm thấy launch_gui.pyw trong thư mục dự án.", vbCritical, "Video Agent Desktop"
    WScript.Quit 1
End If

If Not files.FileExists(pythonw) Then
    MsgBox "Không tìm thấy Python khởi chạy ứng dụng. Hãy cài thư viện một lần rồi thử lại.", vbCritical, "Video Agent Desktop"
    WScript.Quit 1
End If

command = Chr(34) & pythonw & Chr(34) & " " & Chr(34) & launcher & Chr(34)
shell.Run command, 0, False
