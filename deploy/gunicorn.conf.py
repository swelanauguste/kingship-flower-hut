bind = '0.0.0.0:8000'
# One process with a small thread pool keeps SQLite write contention low.
workers = 1
worker_class = 'gthread'
threads = 4
timeout = 60
graceful_timeout = 30
keepalive = 5
worker_tmp_dir = '/tmp'
accesslog = '-'
errorlog = '-'
capture_output = True
# Django handles the trusted proxy header. Do not let Gunicorn rewrite it
# based on its default loopback-only trusted proxy list.
secure_scheme_headers = {}
max_requests = 1000
max_requests_jitter = 100
