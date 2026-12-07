"""The app container's health check (deploy/compose.yml): GET /api/health from inside the container, addressed to
the first allowed host (Django refuses any other Host). Exits 0 when the app answers 200."""
import os
import sys
import urllib.request

host = os.environ["DJANGO_ALLOWED_HOSTS"].split(",")[0].strip().lstrip(".")
request = urllib.request.Request("http://127.0.0.1:8000/api/health", headers={"Host": host})
try:
    with urllib.request.urlopen(request, timeout=5) as response:
        sys.exit(0 if response.status == 200 else 1)
except Exception as error:  # refused while starting, 4xx/5xx
    print(error, file=sys.stderr)
    sys.exit(1)
