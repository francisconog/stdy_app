"""gunicorn for staging and production (deploy/Dockerfile, `app`). nginx in front receives each request whole
before passing it on, so a slow client never holds a worker."""
import os

bind = "0.0.0.0:8000"
# sync workers: about 150 MB each. 3 for production on the 2 GB server, fewer for staging (GUNICORN_WORKERS)
workers = int(os.environ.get("GUNICORN_WORKERS", "3"))
# deck uploads (up to 200 MB) are parsed inside the request (security #12): long enough for the largest deck.
# nginx's proxy_read_timeout (nginx/proxy.inc.template) is a little longer.
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 30
# restart each worker now and then, so a slow leak never grows
max_requests = 1000
max_requests_jitter = 100
worker_tmp_dir = "/dev/shm"  # heartbeat files off the container's disk
control_socket_disable = True  # newer gunicorn's control socket wants a home folder the app's user doesn't have
accesslog = "-"
errorlog = "-"
# the address nginx saw (the edge's): client addresses are in X-Forwarded-For, read through DJANGO_NUM_PROXIES
access_log_format = '%({x-forwarded-for}i)s "%(r)s" %(s)s %(b)s %(M)sms'
