#!/usr/bin/env python3
"""App 推播：讀 Firebase 上手機登記的推播位址，送一則 Web Push。
點通知會開 App 並只列出 ids 這幾間（index.html 讀 ?changes=）。"""

import os
import json
import subprocess
import urllib.request

from pywebpush import webpush, WebPushException

DB = "https://price-tracker-cd800-default-rtdb.asia-southeast1.firebasedatabase.app"
TOKEN_FILE = os.path.expanduser("~/.config/configstore/firebase-tools.json")
VAPID_KEY = os.path.expanduser("~/.config/tainan-house/vapid_private.pem")
APP_URL = "https://tainan-house.web.app/"


def access_token():
    subprocess.run(["firebase", "login:list"], capture_output=True, timeout=60)  # 過期會自動換新
    with open(TOKEN_FILE) as f:
        return json.load(f)["tokens"]["access_token"]


def db(path, method="GET"):
    req = urllib.request.Request(f"{DB}/{path}.json", method=method,
                                 headers={"Authorization": f"Bearer {access_token()}"})
    return json.loads(urllib.request.urlopen(req, timeout=15).read() or "null")


def send(title, body, ids):
    """回傳成功送出的裝置數；手機取消訂閱（404/410）就把那筆刪掉。"""
    subs = db("tainan_push/subs") or {}
    payload = json.dumps({"title": title, "body": body, "url": f"{APP_URL}?changes={','.join(ids)}"},
                         ensure_ascii=False)
    ok = 0
    for sid, s in subs.items():
        try:
            webpush(json.loads(s["sub"]), payload, vapid_private_key=VAPID_KEY,
                    vapid_claims={"sub": "mailto:noreply@tainan-house.web.app"}, ttl=86400,
                    headers={"Urgency": "high"})  # 沒設的話 FCM 用一般優先，手機省電休眠時會延後或丟掉
            ok += 1
        except WebPushException as e:
            if e.response is not None and e.response.status_code in (404, 410):
                db(f"tainan_push/subs/{sid}", "DELETE")
            else:
                raise
    return ok


if __name__ == "__main__":
    print(send("台南找房（測試）", "這是測試通知，點開看 P106", ["P106"]))
