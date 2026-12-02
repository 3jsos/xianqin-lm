' Start the zhouli web server without any console window.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
base = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = base
cmd = "pythonw """ & base & "\serve\web_server.py"" --port 8770"
sh.Run cmd, 0, False
