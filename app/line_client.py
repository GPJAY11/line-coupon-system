import base64, hashlib, hmac, time
import httpx
from .config import settings

API="https://api.line.me"

def verify_signature(body: bytes, signature: str, secret: str|None=None) -> bool:
    secret = secret if secret is not None else settings.line_channel_secret
    if not secret or not signature: return False
    digest=hmac.new(secret.encode(),body,hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode(),signature)

def coupon_payload(start_ts:int|None=None):
    """Verified against LINE Developers coupon guide (2026-12-18).
    expirationDay = days from acquisition to last usable day (end of day).
    maxTicketPerUser appears in coupon detail response but is NOT in the
    documented create request schema, so it is intentionally not sent;
    one-per-user is enforced by this system's DB unique constraint."""
    return {
        "title":"愛思咖啡新朋友見面禮｜滿500折50",
        "description":"單筆消費滿 NT$500 折抵 NT$50。\n領取後 90 天內有效，限使用一次。\n不得兌換現金，不與其他優惠併用，適用商品以愛思咖啡公告為準。\n使用時請出示本券並配合店員核銷。",
        "reward":{"type":"discount","priceInfo":{"type":"fixed","fixedAmount":50}},
        "acquisitionCondition":{"type":"normal"},
        "startTimestamp": start_ts if start_ts is not None else int(time.time()),
        "expirationDay":90,
        "timezone":"ASIA_TAIPEI",
        "visibility":"UNLISTED",
        "maxUseCountPerTicket":1,
        "usageCondition":"單筆消費滿 NT$500 可使用",
    }

class LineClient:
    def __init__(self, token=None):
        self.token=token if token is not None else settings.line_access_token
    @property
    def configured(self): return bool(self.token)
    def _post(self,path,payload):
        if not self.configured: raise RuntimeError("LINE_CHANNEL_ACCESS_TOKEN not configured")
        r=httpx.post(API+path,headers={"Authorization":f"Bearer {self.token}"},json=payload,timeout=15)
        r.raise_for_status()
        return r.json() if r.content else {}
    def create_coupon(self):
        return self._post("/v2/bot/coupon",coupon_payload())
    def push(self,user_id,messages):
        return self._post("/v2/bot/message/push",{"to":user_id,"messages":messages})
    def reply(self,reply_token,messages):
        return self._post("/v2/bot/message/reply",{"replyToken":reply_token,"messages":messages})
    def profile(self,user_id):
        if not self.configured: return {}
        r=httpx.get(f"{API}/v2/bot/profile/{user_id}",headers={"Authorization":f"Bearer {self.token}"},timeout=15)
        return r.json() if r.status_code==200 else {}
