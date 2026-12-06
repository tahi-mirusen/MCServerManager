@echo off
cd /d "%~dp0"
title Minecraft Server (Java 8)

set "JAVA_EXE="
for /d %%d in ("C:\Program Files\Eclipse Adoptium\jdk-8*" "C:\Program Files\Java\jre1.8*" "C:\Program Files\Java\jdk1.8*" "C:\Program Files\Zulu\zulu-8*" "C:\Program Files\Amazon Corretto\jdk1.8*") do (
    if exist "%%~d\bin\java.exe" set "JAVA_EXE=%%~d\bin\java.exe"
)

if not defined JAVA_EXE (
    set "JAVA_EXE=java"
)

set "SERVER_JAR="
for %%f in (forge-*.jar fabric-*.jar server.jar minecraft_server*.jar) do (
    echo "%%f" | findstr /i "installer" > nul
    if errorlevel 1 set "SERVER_JAR=%%f"
)

if not defined SERVER_JAR (
    echo [ERROR] Server .jar file was not found in this folder.
    pause
    exit /b
)

"%JAVA_EXE%" -Xmx4G -Xms4G -jar "%SERVER_JAR%" nogui
pause
