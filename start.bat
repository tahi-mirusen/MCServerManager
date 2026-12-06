@echo off
cd /d "%~dp0"
title Minecraft Server

set "SERVER_JAR="
for %%f in (forge-*.jar fabric-*.jar neoforge-*.jar server.jar minecraft_server*.jar) do (
    echo "%%f" | findstr /i "installer" > nul
    if errorlevel 1 set "SERVER_JAR=%%f"
)

if not defined SERVER_JAR (
    echo [ERROR] Server .jar file was not found in this folder.
    pause
    exit /b
)

java -Xmx4G -Xms4G -jar "%SERVER_JAR%" nogui
pause
