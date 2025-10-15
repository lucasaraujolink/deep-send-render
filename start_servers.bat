@echo off
echo Iniciando servidores...
start cmd /k "cd /d C:\Users\lucas\Desktop\Copia\@@@@ && python app.py"
timeout /t 5
start cmd /k "cd /d C:\Users\lucas\Desktop\Copia\@@@@\whatsapp-server && node robo.js"
echo Servidores iniciados!