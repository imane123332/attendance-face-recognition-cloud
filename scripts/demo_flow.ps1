# Demo flow (local docker-compose)
$AUTH='http://localhost:8001'
$STU='http://localhost:8002'
$ATT='http://localhost:8004'

# Login
$login = Invoke-RestMethod -Method Post -Uri "$AUTH/auth/login" -ContentType 'application/json' -Body '{"email":"teacher@demo.local","password":"teacher123"}'
$token = $login.access_token
$h = @{ Authorization = "Bearer $token" }

Write-Host "Token OK. Role=$($login.role)"

# List modules
Invoke-RestMethod -Uri "$STU/modules" -Headers $h

# Create session (needs a real photo file path)
# $form = @{ module_id='<MODULE_UUID>'; session_date='2026-12-14'; photo = Get-Item '.\group.jpg' }
# Invoke-RestMethod -Method Post -Uri "$ATT/sessions" -Headers $h -Form $form
