@rem SPDX-License-Identifier: AGPL-3.0-only
@echo off
setlocal EnableExtensions
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0devctl.ps1" %*
exit /b %ERRORLEVEL%
