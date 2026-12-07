import os
import statistics
import time

import psycopg

conn = psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=30)
conn.execute("select 1")  # the first call can wake a suspended compute
times = []
for _ in range(30):
    start = time.perf_counter()
    conn.execute("select 1")
    times.append((time.perf_counter() - start) * 1000)
print(f"median {statistics.median(times):.0f} ms, max {max(times):.0f} ms per round trip")
