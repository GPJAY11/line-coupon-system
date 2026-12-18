import csv, hashlib, hmac, io, secrets, time
from datetime import datetime, timezone
from fastapi import FastAPI, Request, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, PlainTextResponse, Response
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker, Session
from .config import settings
from .models import Base, Member, Coupon, Redemption, WebhookEvent, AdminUser, AuditLog
from .line_client import LineClient, verify_signature
from .services import ensure_member_and_coupon, find_coupon_by_token, validate_coupon, redeem, TAIPEI

engine=create_engine(settings.normalized_db_url(),pool_pre_ping=True,
    connect_args={"check_same_thread":False} if settings.normalized_db_url().startswith("sqlite") else {})
SessionLocal=sessionmaker(bind=engine,expire_on_commit=False)
Base.metadata.create_all(engine)
app=FastAPI(title="愛思咖啡 LINE 會員優惠券系統")

def db_dep():
    db=SessionLocal()
    try: yield db
    finally: db.close()

# --- auth ---
def hash_pw(pw,salt=None):
    salt=salt or secrets.token_hex(16)
    h=hashlib.pbkdf2_hmac("sha256",pw.encode(),bytes.fromhex(salt),200_000).hex()
    return f"{salt}${h}"
def check_pw(pw,stored):
    try:
        salt,h=stored.split("$",1)
        return hmac.compare_digest(hash_pw(pw,salt).split("$",1)[1],h)
    except Exception: return False
def ensure_admin(db):
    if settings.admin_password and not db.scalar(select(AdminUser).where(AdminUser.username==settings.admin_username)):
        db.add(AdminUser(username=settings.admin_username,password_hash=hash_pw(settings.admin_password),role="owner")); db.commit()
def make_cookie(username):
    exp=str(int(time.time())+86400*7)
    sig=hmac.new(settings.session_secret.encode(),f"{username}.{exp}".encode(),hashlib.sha256).hexdigest()
    return f"{username}.{exp}.{sig}"
def current_admin(request:Request,db:Session):
    raw=request.cookies.get("session","")
    try:
        username,exp,sig=raw.rsplit(".",2)
        expected=hmac.new(settings.session_secret.encode(),f"{username}.{exp}".encode(),hashlib.sha256).hexdigest()
        if int(exp)<time.time() or not hmac.compare_digest(sig,expected): return None
    except Exception: return None
    return db.scalar(select(AdminUser).where(AdminUser.username==username,AdminUser.status=="active"))
def require_admin(request,db):
    a=current_admin(request,db)
    if not a: raise HTTPException(401,"請先登入")
    return a

PAGE="""<!doctype html><html lang=zh-Hant><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>愛思咖啡</title><style>
body{font-family:system-ui;background:#111;color:#f5ead6;margin:0;padding:24px}
.card{max-width:720px;margin:auto;background:#1d1710;border:1px solid #c9a227;border-radius:16px;padding:24px}
input,button{width:100%;padding:12px;margin:8px 0;border-radius:10px;border:1px solid #c9a227;box-sizing:border-box}
button{background:#c9a227;color:#111;font-weight:700} a{color:#e8c766}
</style><div class=card>{body}</div></html>"""
def page(body): return HTMLResponse(PAGE.replace("{body}",body))

@app.get("/health")
def health(): return {"ok":True,"line_configured":bool(settings.line_access_token and settings.line_channel_secret),
                      "coupon_configured":bool(settings.line_coupon_id)}

@app.get("/",response_class=HTMLResponse)
def home(): return page("<h1>愛思咖啡 COFFEE OF EYES</h1><p>尋你所愛，愛你所思。</p><p><a href=/admin>店家後台</a></p>")

WELCOME="歡迎來到愛思咖啡 COFFEE OF EYES ☕\n尋你所愛，愛你所思。\n新朋友見面禮送給你：單筆滿 NT$500 折 NT$50，領取後 90 天內有效。\n輸入「我的優惠券」可查詢效期。"

@app.post("/webhook")
async def webhook(request:Request,db:Session=Depends(db_dep)):
    body=await request.body()
    if not verify_signature(body,request.headers.get("x-line-signature","")):
        raise HTTPException(403,"invalid signature")
    payload=await request.json()
    client=LineClient()
    for ev in payload.get("events",[]):
        eid=ev.get("webhookEventId") or f"{ev.get('timestamp')}-{ev.get('type')}-{(ev.get('source') or {}).get('userId','')}"
        if db.scalar(select(WebhookEvent).where(WebhookEvent.event_id==eid)):
            continue
        rec=WebhookEvent(event_id=eid,event_type=ev.get("type","unknown")); db.add(rec); db.commit()
        try:
            handle_event(db,ev,client)
            rec.processing_status="done"; rec.processed_at=datetime.now(timezone.utc)
        except Exception as e:
            rec.processing_status="error"; rec.error_message=str(e)[:500]
        db.commit()
    return {"ok":True}

def handle_event(db,ev,client):
    uid=(ev.get("source") or {}).get("userId")
    if not uid: return
    if ev.get("type")=="unfollow":
        m=db.scalar(select(Member).where(Member.line_user_id==uid))
        if m: m.status="blocked"; db.commit()
        return
    if ev.get("type")=="follow":
        profile=client.profile(uid) if client.configured else {}
        member,coupon,created,raw=ensure_member_and_coupon(db,uid,profile.get("displayName"),settings.line_coupon_id or None)
        db.commit()
        if created and client.configured:
            msgs=[{"type":"text","text":WELCOME}]
            if settings.line_coupon_id:
                msgs.append({"type":"coupon","couponId":settings.line_coupon_id})
            if raw:
                msgs.append({"type":"text","text":f"到店核銷頁（請出示給店員）：\n{settings.public_base_url}/my-coupon?token={raw}"})
            client.push(uid,msgs)
            coupon.line_sent=True; member.welcome_coupon_sent_at=datetime.now(timezone.utc); db.commit()
        return
    if ev.get("type")=="message" and (ev.get("message") or {}).get("type")=="text":
        text=ev["message"]["text"].strip()
        reply=answer_text(db,uid,text)
        token=ev.get("replyToken")
        if token and client.configured:
            client.reply(token,[{"type":"text","text":reply}])

BEANS="豆單（200g）：露西藝伎650、芭絲特700、天使藝伎700、神燈650、格林藝伎750、芒果莊園700、莫札特750、蕭邦圓舞曲750、谷吉樂蒂村750、花貝果娜600、野玫瑰1000、艷夏花荔1500。想喝哪支直接留言給我☕"

def answer_text(db,uid,text):
    if any(k in text for k in ["優惠券","我的券","效期"]):
        m=db.scalar(select(Member).where(Member.line_user_id==uid))
        c=db.scalar(select(Coupon).where(Coupon.member_id==m.id)) if m else None
        if not c: return "目前查不到你的新朋友見面禮，請留言找老闆確認。"
        exp=c.expires_at
        if exp.tzinfo is None: exp=exp.replace(tzinfo=timezone.utc)
        return (f"你的新朋友見面禮：滿 NT${c.minimum_spend} 折 NT${c.discount_amount}，"
                f"狀態 {c.status}，效期至 {exp.astimezone(TAIPEI):%Y-%m-%d}（Asia/Taipei）。限用一次，不與其他優惠併用。")
    if "豆單" in text or "價格" in text: return BEANS
    if "遊戲" in text: return "咖啡小遊戲：\nhttps://gpjay11.github.io/coffee-jump/\nhttps://gpjay11.github.io/coffee-block-puzzle/\nhttps://gpjay11.github.io/coffee-runner/"
    if "團購" in text: return "團購社團：https://www.facebook.com/groups/coffeeofeyes"
    return "收到，我是 Jack。輸入「豆單」「遊戲」「團購」「我的優惠券」，或直接留言想聊的咖啡，我會親自回覆☕"

@app.get("/my-coupon",response_class=HTMLResponse)
def my_coupon(token:str,db:Session=Depends(db_dep)):
    c=find_coupon_by_token(db,token)
    if not c: return page("<h2>找不到優惠券</h2>")
    exp=c.expires_at
    if exp.tzinfo is None: exp=exp.replace(tzinfo=timezone.utc)
    return page(f"""<h2>愛思咖啡新朋友見面禮</h2>
    <p>滿 NT${c.minimum_spend} 折 NT${c.discount_amount}｜狀態：{c.status}</p>
    <p>效期至 {exp.astimezone(TAIPEI):%Y-%m-%d}</p>
    <img alt=QR src="/qr?token={token}" width=240>
    <p>請出示給店員掃描核銷，顧客自行開啟不會核銷。</p>""")

@app.get("/qr")
def qr(token:str):
    import segno
    buf=io.BytesIO(); segno.make(f"{settings.public_base_url}/admin/redeem?token={token}").save(buf,kind="svg",scale=6)
    return Response(buf.getvalue(),media_type="image/svg+xml")

@app.get("/admin/login",response_class=HTMLResponse)
def login_page(): return page("""<h2>店家登入</h2><form method=post>
<input name=username placeholder=帳號 required><input name=password type=password placeholder=密碼 required>
<button>登入</button></form>""")

@app.post("/admin/login")
def login(username:str=Form(...),password:str=Form(...),db:Session=Depends(db_dep)):
    ensure_admin(db)
    a=db.scalar(select(AdminUser).where(AdminUser.username==username,AdminUser.status=="active"))
    if not a or not check_pw(password,a.password_hash): raise HTTPException(401,"帳號或密碼錯誤")
    r=RedirectResponse("/admin",303); r.set_cookie("session",make_cookie(username),httponly=True,samesite="lax",secure=settings.public_base_url.startswith("https"))
    return r

@app.get("/admin",response_class=HTMLResponse)
def dashboard(request:Request,db:Session=Depends(db_dep)):
    a=require_admin(request,db)
    total=db.scalar(select(func.count()).select_from(Member)) or 0
    issued=db.scalar(select(func.count()).select_from(Coupon).where(Coupon.status=="issued")) or 0
    redeemed=db.scalar(select(func.count()).select_from(Coupon).where(Coupon.status=="redeemed")) or 0
    sales=db.scalar(select(func.coalesce(func.sum(Redemption.original_amount),0))) or 0
    return page(f"""<h2>愛思咖啡後台（{a.username}／{a.role}）</h2>
    <p>會員 {total}｜待使用券 {issued}｜已核銷 {redeemed}｜核銷消費總額 NT${sales}</p>
    <p><a href=/admin/redeem>QR／手動核銷</a>｜<a href=/admin/members>會員清單</a>｜<a href=/admin/export.csv>CSV 匯出</a></p>""")

@app.get("/admin/redeem",response_class=HTMLResponse)
def redeem_page(request:Request,token:str="",db:Session=Depends(db_dep)):
    require_admin(request,db)
    return page(f"""<h2>核銷</h2><form method=post action=/admin/redeem/preview>
    <input name=token value="{token}" placeholder="掃描或貼上核銷 token" required>
    <input name=amount type=number min=0 placeholder="消費金額" required>
    <button>驗證（未滿500會拒絕）</button></form>
    <script>if('BarcodeDetector' in window){{/* 手機瀏覽器可掃 QR 後把 token 貼上；相機權限由瀏覽器控制 */}}</script>""")

@app.post("/admin/redeem/preview",response_class=HTMLResponse)
def redeem_preview(request:Request,token:str=Form(...),amount:int=Form(...),db:Session=Depends(db_dep)):
    require_admin(request,db)
    c=find_coupon_by_token(db,token); ok,msg=validate_coupon(c,amount)
    if not ok: return page(f"<h2>不能核銷</h2><p>{msg}</p><a href=/admin/redeem>返回</a>")
    return page(f"""<h2>確認核銷</h2><p>消費 NT${amount}，折抵 NT${c.discount_amount}，實收 NT${amount-c.discount_amount}</p>
    <form method=post action=/admin/redeem/confirm>
    <input type=hidden name=token value="{token}"><input type=hidden name=amount value="{amount}">
    <input name=transaction_reference placeholder="交易編號（選填）"><button>店員確認核銷</button></form>""")

@app.post("/admin/redeem/confirm",response_class=HTMLResponse)
def redeem_confirm(request:Request,token:str=Form(...),amount:int=Form(...),
                   transaction_reference:str=Form(""),db:Session=Depends(db_dep)):
    a=require_admin(request,db)
    try:
        red=redeem(db,token,amount,a.username,transaction_reference or None)
    except ValueError as e:
        return page(f"<h2>核銷失敗</h2><p>{e}</p>")
    return page(f"<h2>核銷完成</h2><p>實收 NT${red.final_amount}</p><a href=/admin>回後台</a>")

@app.get("/admin/members",response_class=HTMLResponse)
def members(request:Request,q:str="",db:Session=Depends(db_dep)):
    require_admin(request,db)
    rows=db.scalars(select(Member).order_by(Member.id.desc()).limit(200)).all()
    items="".join(f"<li>{m.display_name or ''}｜{m.status}｜{m.joined_at}</li>" for m in rows)
    return page(f"<h2>會員</h2><ul>{items}</ul>")

@app.get("/admin/export.csv")
def export_csv(request:Request,db:Session=Depends(db_dep)):
    a=require_admin(request,db)
    if a.role not in ("owner","admin"): raise HTTPException(403,"權限不足")
    out=io.StringIO(); w=csv.writer(out); w.writerow(["member_id","display_name","status","joined_at","coupon_status","expires_at"])
    for m in db.scalars(select(Member)).all():
        c=db.scalar(select(Coupon).where(Coupon.member_id==m.id))
        w.writerow([m.id,m.display_name,m.status,m.joined_at,c.status if c else "",c.expires_at if c else ""])
    return PlainTextResponse(out.getvalue(),media_type="text/csv")
