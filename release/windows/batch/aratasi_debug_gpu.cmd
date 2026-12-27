@echo off
echo Starting aratasi with GPU debugging options, log files will be created
echo in your temp folder, windows explorer will open after you close aratasi
echo to help you find them.
echo.
echo If you report a problem, please attach both
echo aratasi_debug_output.txt and aratasi_system_info.txt.
echo.
pause
echo.
echo Starting aratasi and waiting for it to exit....
setlocal

set PYTHONPATH=
set DEBUGLOGS="%temp%\aratasi\debug_logs"
set VK_LOADER_DEBUG=all
mkdir "%DEBUGLOGS%" > NUL 2>&1

"%~dp0\aratasi" --debug --debug-gpu --log cycles --python-expr "import bpy; bpy.context.preferences.filepaths.temporary_directory=r'%DEBUGLOGS%'; bpy.ops.wm.sysinfo(filepath=r'%DEBUGLOGS%\aratasi_system_info.txt')" > "%DEBUGLOGS%\aratasi_debug_output.txt" 2>&1 < %0
explorer "%DEBUGLOGS%"
