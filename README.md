# 愛思咖啡 COFFEE OF EYES｜LINE 會員優惠券系統

尋你所愛，愛你所思。新好友加入 → 自動建會員 → 發「滿500折50」券（領取後90天、限用一次、每人一次）→ 店員掃 QR 核銷（後端強制滿500）→ 到期前7天/1天提醒。

## 現況（誠實標示）
- 程式已完成並通過自動化測試（6 passed）與本機 smoke test。
- **尚未部署、尚未連線 LINE**：需要 Lin 在 Render 自行填入 Channel Secret / Access Token（不要貼聊天或 email）。
- LINE 原生券不能強制滿500，滿額檢查在自有核銷後端執行。
- `maxTicketPerUser` 出現在券詳情回應，但不在官方建立請求 schema，故不送此欄位；每人一次由 DB unique constraint 強制。
- LINE 原生券效期自使用者「領取」起算 90 天至當日結束；自有 QR 券效期自發放日起算 90 天至 Asia/Taipei 當日 23:59，店員核銷以自有系統為準。請引導好友加入後盡快領券。

官方文件：https://developers.line.biz/en/docs/messaging-api/send-coupons-to-users/

## 本機執行
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # 本機可先用 sqlite
DATABASE_URL='sqlite:///./dev.db' LINE_CHANNEL_SECRET=dev ADMIN_PASSWORD=change-me \
  .venv/bin/uvicorn app.main:app --reload
.venv/bin/python -m pytest tests -q
.venv/bin/python -m scripts.create_coupon --dry-run
```

## 部署步驟（Render + GitHub）
1. 把本資料夾推到 GitHub（.env、.venv 不可提交，見 .gitignore）。
2. LINE Official Account Manager（@aux7541c）→ 設定 → Messaging API → 啟用，選 provider（指定後不可改，建議 COFFEE OF EYES）。
3. LINE Developers Console → 該 channel：Basic settings 取得 Channel Secret；Messaging API 分頁發行 Channel Access Token。
4. Render → New Blueprint → 選 repo（讀 render.yaml，含 Web Service、Cron、PostgreSQL）。
5. 在 Render Environment Variables 自行填：`LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN`、`ADMIN_PASSWORD`、`PUBLIC_BASE_URL`（Render 網址）。
6. 建立 LINE 原生券（一次）：在 Render Shell 執行 `python -m scripts.create_coupon`，把回傳 couponId 填回環境變數 `LINE_COUPON_ID` 並重新部署。
7. LINE Developers → Messaging API → Webhook URL 填 `https://<render網址>/webhook` → Verify → 開啟 Use webhook。
8. 官方帳號回應設定：若要由程式回覆，關閉內建歡迎/自動回應避免重複；保留手動聊天。
9. 用自己的 LINE 封鎖再解除/新帳號加入測試：收到歡迎+券、輸入「我的優惠券」、店員後台 `/admin` 登入核銷 499 被拒、500 成功、再次核銷被拒。

## 功能
- Webhook 簽章驗證、event 去重、follow/unfollow、重送不重複發券、封鎖重加不重領。
- 會員/券/核銷/管理員/稽核/通知紀錄資料表（PostgreSQL，啟動自動建表）。
- QR token 高熵隨機、DB 只存 SHA-256 hash、不暴露 LINE User ID；顧客開啟不核銷，店員登入確認才核銷；原子更新防同時核銷。
- 後台：統計、會員清單、核銷、CSV 匯出（owner/admin）；staff 只能核銷。
- 到期提醒 cron（每日 09:00 台灣時間，render.yaml UTC 01:00），每券每種提醒只送一次，封鎖者不送。
- AI 客服介面：目前為規則式回答（豆單/遊戲/團購/我的優惠券，只查自己的券、不能核銷）；`AI_API_KEY/AI_BASE_URL/AI_MODEL` 預留，未填不影響運作。

## 上線檢查
- [ ] Render 環境變數填妥且未提交 Git
- [ ] couponId 已建立並填入
- [ ] Webhook Verify 成功
- [ ] 實測新好友、499/500、重複核銷、過期券
- [ ] 後台密碼已改、owner 帳號確認
- [ ] 資料庫備份開啟（Render PostgreSQL 備份設定）
