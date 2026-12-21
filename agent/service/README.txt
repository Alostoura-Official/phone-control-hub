# Phone Control Hub Agent v3 — Windows service wrapper
#
# Install with NSSM (recommended, https://nssm.cc):
#   nssm install PhoneControlHubAgent "C:\Python312\python.exe" "C:\phone-control-hub\agent\agent_server.py --port 8443"
#   nssm set PhoneControlHubAgent AppDirectory C:\phone-control-hub
#   nssm start PhoneControlHubAgent
#
# Or with sc.exe + this wrapper:
#   sc create PhoneControlHubAgent binPath= "C:\phone-control-hub\agent\service\win_service.exe" start= auto
#   sc start PhoneControlHubAgent
#
# Python-only alternative (pywin32):
#   python -m pip install pywin32
#   python agent\service\win_service.py install
Set-Service -Name "placeholder" -ErrorAction SilentlyContinue
