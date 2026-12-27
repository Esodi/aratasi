@echo off
echo Starting aratasi with Cycles logging options, log files will be created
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
set "DEBUGLOGS=%temp%\aratasi\debug_logs"
mkdir "%DEBUGLOGS%" > NUL 2>&1

"%~dp0\aratasi" --debug --log cycles --log-level 4 --python-expr "import bpy; bpy.context.preferences.filepaths.temporary_directory=r'%DEBUGLOGS%'; bpy.ops.wm.sysinfo(filepath=r'%DEBUGLOGS%\aratasi_system_info.txt')" > "%DEBUGLOGS%\aratasi_debug_output.txt" 2>&1 < %0
explorer "%DEBUGLOGS%"
