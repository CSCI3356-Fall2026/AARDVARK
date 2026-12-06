import os

bind = "0.0.0.0:" + os.environ.get("PORT", "10000")
workers = int(os.environ.get("WEB_CONCURRENCY", "1"))
threads = 2
worker_class = "gthread"
timeout = 60
accesslog = "-"
errorlog = "-"
max_requests = 1000
max_requests_jitter = 100
# Render manages deploys/restarts; no writable home/control socket is needed.
control_socket_disable = True
