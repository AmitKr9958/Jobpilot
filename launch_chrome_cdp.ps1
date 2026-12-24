Remove-Item 'C:\Users\amitk\AppData\Local\jobpilot-ext-test' -Recurse -Force -ErrorAction SilentlyContinue
$null = New-Item -ItemType Directory -Path 'C:\Users\amitk\AppData\Local\jobpilot-ext-test'
$chrome = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
Start-Process $chrome -ArgumentList '--no-sandbox','--disable-dev-shm-usage','--disable-gpu','--remote-debugging-port=9224','--remote-allow-origins=*','--user-data-dir=C:\Users\amitk\AppData\Local\jobpilot-ext-test','--disable-features=DisableLoadExtensionCommandLineSwitch','--load-extension=D:\jobpilot-pro\apps\extension\dist','--disable-extensions-except=D:\jobpilot-pro\apps\extension\dist','--no-first-run','--no-default-browser-check','http://127.0.0.1:8765/blank.html'
Start-Sleep -Seconds 5
Write-Host "Chrome started"