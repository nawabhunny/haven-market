import os, sqlite3, secrets
from datetime import datetime, timezone
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

DB=os.getenv("HM_DB","havenmarket.db")
ADMIN_KEY=os.getenv("HM_ADMIN_KEY","")
BRIDGE_KEY=os.getenv("HM_BRIDGE_KEY","")
app=FastAPI(title="Haven Market API",version="1.0")
origins=os.getenv("HM_ALLOWED_ORIGINS","*").split(",")
app.add_middleware(CORSMiddleware,allow_origins=origins,allow_credentials=False,allow_methods=["GET","POST"],allow_headers=["Authorization","Content-Type"])

def db():
    c=sqlite3.connect(DB);c.row_factory=sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS announcements(id INTEGER PRIMARY KEY AUTOINCREMENT,channel_id TEXT NOT NULL,title TEXT,message TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'queued',created_at TEXT NOT NULL)""")
    c.commit();return c
def check(value,expected):
    if not expected or not secrets.compare_digest(value or "",expected): raise HTTPException(401,"Unauthorized")
def admin(auth): check(auth.removeprefix("Bearer ").strip() if auth else "",ADMIN_KEY)
def bridge(auth): check(auth.removeprefix("Bearer ").strip() if auth else "",BRIDGE_KEY)
class Announcement(BaseModel):
    channel_id:str=Field(min_length=5,max_length=30)
    title:str=Field(default="",max_length=256)
    message:str=Field(min_length=1,max_length=1900)
@app.get("/api/health")
def health(authorization:str|None=Header(default=None)):
    admin(authorization);c=db()
    queued=c.execute("SELECT COUNT(*) n FROM announcements WHERE status='queued'").fetchone()["n"]
    connected=c.execute("SELECT value FROM meta WHERE key='bot_seen'").fetchone() if c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='meta'").fetchone() else None
    return {"api":"online","bot_connected":bool(connected and (datetime.now(timezone.utc)-datetime.fromisoformat(connected["value"])).total_seconds()<90),"queued_announcements":queued}
@app.get("/api/announcements")
def list_announcements(authorization:str|None=Header(default=None)):
    admin(authorization);c=db();rows=c.execute("SELECT * FROM announcements ORDER BY id DESC LIMIT 50").fetchall()
    return {"items":[dict(r) for r in rows]}
@app.post("/api/announcements")
def create_announcement(item:Announcement,authorization:str|None=Header(default=None)):
    admin(authorization);c=db();cur=c.execute("INSERT INTO announcements(channel_id,title,message,status,created_at) VALUES(?,?,?,'queued',?)",(item.channel_id,item.title,item.message,datetime.now(timezone.utc).isoformat()));c.commit()
    return {"id":cur.lastrowid,"status":"queued"}
@app.get("/bridge/poll")
def poll(authorization:str|None=Header(default=None)):
    bridge(authorization);c=db();now=datetime.now(timezone.utc).isoformat()
    c.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT)")
    c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('bot_seen',?)",(now,))
    row=c.execute("SELECT * FROM announcements WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
    if not row:c.commit();return {"item":None}
    c.execute("UPDATE announcements SET status='sending' WHERE id=?",(row["id"],));c.commit()
    return {"item":dict(row)}
@app.post("/bridge/result/{item_id}")
def result(item_id:int,body:dict,authorization:str|None=Header(default=None)):
    bridge(authorization);status=body.get("status")
    if status not in ("sent","failed"):raise HTTPException(400,"status must be sent or failed")
    c=db();c.execute("UPDATE announcements SET status=? WHERE id=?",(status,item_id));c.commit();return {"ok":True}
