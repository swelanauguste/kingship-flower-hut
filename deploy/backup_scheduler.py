"""Run the online backup daily at 06:15 UTC (02:15 Saint Lucia)."""
import subprocess
import time
from datetime import datetime, timedelta, timezone

while True:
    now = datetime.now(timezone.utc)
    scheduled = now.replace(hour=6, minute=15, second=0, microsecond=0)
    if scheduled <= now:
        scheduled += timedelta(days=1)
    print(f'Next Flower Hunt backup: {scheduled.isoformat()}', flush=True)
    time.sleep((scheduled - now).total_seconds())
    for attempt in range(3):
        result = subprocess.run(['python', 'manage.py', 'backup_store', '--directory', '/backups'])
        if result.returncode == 0:
            break
        print(f'Backup attempt {attempt + 1} failed.', flush=True)
        if attempt < 2:
            time.sleep(300)
