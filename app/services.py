import hashlib, secrets
from datetime import datetime, timedelta, timezone, time as dtime
from zoneinfo import ZoneInfo
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from .models import Member, Coupon, Redemption, AuditLog

TAIPEI=ZoneInfo("Asia/Taipei")

def expiry_from(issued: datetime) -> datetime:
    """Own-system expiry: end of day (Asia/Taipei) 90 days after issuance date.
    LINE native ticket expiry counts from user acquisition/claim; staff
    redemption in this system is authoritative for the NT$500 threshold."""
    local=issued.astimezone(TAIPEI)
    d=local.date()+timedelta(days=90)
    return datetime.combine(d,dtime(23,59,59),tzinfo=TAIPEI).astimezone(timezone.utc)

def hash_token(token:str)->str:
    return hashlib.sha256(token.encode()).hexdigest()

def ensure_member_and_coupon(db,line_user_id,display_name=None,line_coupon_id=None):
    """Idempotent: re-follow / redelivery never creates a second welcome coupon.
    Returns (member, coupon, created_coupon, raw_token_or_None). Raw token only
    available at creation; only its hash is stored."""
    member=db.scalar(select(Member).where(Member.line_user_id==line_user_id))
    if member is None:
        member=Member(line_user_id=line_user_id,display_name=display_name,status="active")
        db.add(member); db.flush()
    else:
        member.status="active"
        if display_name: member.display_name=display_name
    coupon=db.scalar(select(Coupon).where(Coupon.member_id==member.id,Coupon.campaign=="welcome_500_50"))
    if coupon: return member,coupon,False,None
    raw=secrets.token_urlsafe(32)
    now=datetime.now(timezone.utc)
    coupon=Coupon(member_id=member.id,line_coupon_id=line_coupon_id,token_hash=hash_token(raw),
                  issued_at=now,expires_at=expiry_from(now),status="issued")
    db.add(coupon)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        member=db.scalar(select(Member).where(Member.line_user_id==line_user_id))
        coupon=db.scalar(select(Coupon).where(Coupon.member_id==member.id,Coupon.campaign=="welcome_500_50"))
        return member,coupon,False,None
    return member,coupon,True,raw

def find_coupon_by_token(db,token):
    return db.scalar(select(Coupon).where(Coupon.token_hash==hash_token(token.strip())))

def validate_coupon(coupon,amount,now=None):
    now=now or datetime.now(timezone.utc)
    if coupon is None: return False,"找不到優惠券"
    exp=coupon.expires_at
    if exp.tzinfo is None: exp=exp.replace(tzinfo=timezone.utc)
    if coupon.status=="redeemed": return False,"優惠券已使用"
    if coupon.status!="issued": return False,f"優惠券狀態為 {coupon.status}"
    if now>exp: return False,"優惠券已過期"
    if amount<coupon.minimum_spend:
        return False,f"未滿 NT${coupon.minimum_spend}，尚差 NT${coupon.minimum_spend-amount}"
    return True,"可核銷"

def redeem(db,token,amount,staff_id,transaction_reference=None):
    coupon=find_coupon_by_token(db,token)
    ok,msg=validate_coupon(coupon,amount)
    if not ok: raise ValueError(msg)
    # Atomic claim: only one concurrent request can flip issued -> redeemed
    res=db.execute(update(Coupon).where(Coupon.id==coupon.id,Coupon.status=="issued")
                   .values(status="redeemed"))
    if res.rowcount!=1:
        db.rollback(); raise ValueError("優惠券已被核銷")
    red=Redemption(coupon_id=coupon.id,original_amount=amount,
                   discount_amount=coupon.discount_amount,
                   final_amount=amount-coupon.discount_amount,
                   staff_id=staff_id,transaction_reference=transaction_reference)
    db.add(red)
    db.add(AuditLog(actor=staff_id,action="redeem",detail=f"coupon={coupon.id} amount={amount}"))
    db.commit(); db.refresh(red)
    return red
