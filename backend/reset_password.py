"""Forgot the head coach's password and nobody else can reset it?  Run this ON THE SERVER:

    py reset_password.py <username>            (asks for the new password)

It writes a new password hash straight into the database (backend/instance/teamora.db, or $TEAMORA_DATA) and logs
that account out everywhere. Normal members do not need it: the head coach / an assistant resets their password
in the app (Roster -> Team members)."""
import getpass
import os
import sqlite3
import sys
from pathlib import Path

from werkzeug.security import generate_password_hash

data = Path(os.environ.get("TEAMORA_DATA", Path(__file__).resolve().parent / "instance"))
if len(sys.argv) != 2:
    sys.exit(__doc__)
con = sqlite3.connect(data / "teamora.db")
row = con.execute("SELECT id, role FROM users WHERE username=?", (sys.argv[1],)).fetchone()
if not row:
    sys.exit(f"No user '{sys.argv[1]}' in {data / 'teamora.db'}")
pw = getpass.getpass("New password (min. 6 characters): ")
if len(pw) < 6 or pw != getpass.getpass("Repeat it: "):
    sys.exit("Too short, or the two passwords differ - nothing changed.")
con.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(pw), row[0]))
con.commit()
print(f"Done - {sys.argv[1]} ({row[1]}) can log in with the new password.")
