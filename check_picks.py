import sqlite3
c = sqlite3.connect("data/log.db")
c.row_factory = sqlite3.Row
for r in c.execute("select * from picks order by day desc limit 12"):
    print(dict(r))
