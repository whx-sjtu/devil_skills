@echo off
REM Set up the Crusoe GPU pool for YOUR account, from this PC.
REM It runs cgp on the login node through any of the keys in this skill's ssh_key/ folder.
REM
REM   install.cmd          install rules + start the keeper and publish services
REM   install.cmd check    only report whether the services are running
REM
REM Host defaults to crusoe-v3 from your ~/.ssh/config. Override with CGP_HOST if your alias is different.

set "HOST=%CGP_HOST%"
if "%HOST%"=="" set "HOST=crusoe-v3"
set "CGP=/shared_nfs/crusoe-pool/bin/cgp"

if /I "%~1"=="check" goto check

echo Installing crusoe-pool for your account on %HOST% ...
ssh -o BatchMode=yes %HOST% "%CGP% install && %CGP% service start"
if errorlevel 1 (
  echo.
  echo install failed. Check that ssh to %HOST% works without a password: ssh %HOST% hostname
  pause
  exit /b 1
)

:check
echo.
echo Services on %HOST% (cgp-keep and cgp-publish should both say "active running"):
ssh -o BatchMode=yes %HOST% %CGP% service status
echo.
echo Done. Use the pool from this PC with:  ssh %HOST% %CGP% status
pause
