Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "E:\Projects\jarvis"
WshShell.Run """E:\Projects\jarvis\run_autostart.bat""", 0, False
