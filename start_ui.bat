@echo off
rem Text-to-speech now lives inside Khmer Video Studio (tab "🎙 សំឡេង AI"), one app on one port (7870).
rem The old separate Gradio app (port 7860) is still available:  python scripts\app.py
call "%~dp0start_studio.bat" %*
