from datetime import datetime, timezone
from sqlalchemy import String, Integer, DateTime, ForeignKey, UniqueConstraint, Boolean, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

def now(): return datetime.now(timezone.utc)
class Base(DeclarativeBase): pass

class Member(Base):
    __tablename__="members"
    id:Mapped[int]=mapped_column(primary_key=True)
    line_user_id:Mapped[str]=mapped_column(String(64),unique=True,index=True)
    display_name:Mapped[str|None]=mapped_column(String(128),nullable=True)
    status:Mapped[str]=mapped_column(String(20),default="active")
    joined_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    welcome_coupon_sent_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now,onupdate=now)
    coupons=relationship("Coupon",back_populates="member")

class Coupon(Base):
    __tablename__="coupons"
    __table_args__=(UniqueConstraint("member_id","campaign",name="uq_member_campaign"),)
    id:Mapped[int]=mapped_column(primary_key=True)
    member_id:Mapped[int]=mapped_column(ForeignKey("members.id"),index=True)
    campaign:Mapped[str]=mapped_column(String(64),default="welcome_500_50")
    line_coupon_id:Mapped[str|None]=mapped_column(String(128),nullable=True)
    token_hash:Mapped[str]=mapped_column(String(64),unique=True,index=True)
    discount_amount:Mapped[int]=mapped_column(Integer,default=50)
    minimum_spend:Mapped[int]=mapped_column(Integer,default=500)
    issued_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    expires_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    status:Mapped[str]=mapped_column(String(20),default="issued",index=True)
    line_sent:Mapped[bool]=mapped_column(Boolean,default=False)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    member=relationship("Member",back_populates="coupons")

class Redemption(Base):
    __tablename__="redemptions"
    id:Mapped[int]=mapped_column(primary_key=True)
    coupon_id:Mapped[int]=mapped_column(ForeignKey("coupons.id"),unique=True)
    original_amount:Mapped[int]=mapped_column(Integer)
    discount_amount:Mapped[int]=mapped_column(Integer)
    final_amount:Mapped[int]=mapped_column(Integer)
    staff_id:Mapped[str]=mapped_column(String(64))
    transaction_reference:Mapped[str|None]=mapped_column(String(128),nullable=True)
    redeemed_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class WebhookEvent(Base):
    __tablename__="webhook_events"
    id:Mapped[int]=mapped_column(primary_key=True)
    event_id:Mapped[str]=mapped_column(String(128),unique=True,index=True)
    event_type:Mapped[str]=mapped_column(String(64))
    received_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    processed_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    processing_status:Mapped[str]=mapped_column(String(20),default="received")
    error_message:Mapped[str|None]=mapped_column(Text,nullable=True)

class AdminUser(Base):
    __tablename__="admin_users"
    id:Mapped[int]=mapped_column(primary_key=True)
    username:Mapped[str]=mapped_column(String(64),unique=True)
    password_hash:Mapped[str]=mapped_column(String(256))
    role:Mapped[str]=mapped_column(String(20),default="staff")
    status:Mapped[str]=mapped_column(String(20),default="active")
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class AuditLog(Base):
    __tablename__="audit_logs"
    id:Mapped[int]=mapped_column(primary_key=True)
    actor:Mapped[str]=mapped_column(String(64))
    action:Mapped[str]=mapped_column(String(128))
    detail:Mapped[str|None]=mapped_column(Text,nullable=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

class NotificationLog(Base):
    __tablename__="notification_logs"
    __table_args__=(UniqueConstraint("coupon_id","kind",name="uq_notif"),)
    id:Mapped[int]=mapped_column(primary_key=True)
    coupon_id:Mapped[int]=mapped_column(ForeignKey("coupons.id"))
    kind:Mapped[str]=mapped_column(String(32))
    status:Mapped[str]=mapped_column(String(20),default="sent")
    sent_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
