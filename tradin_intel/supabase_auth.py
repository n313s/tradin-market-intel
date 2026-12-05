"""Supabase Auth helpers for Tradin Market Intel."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

def _call(base_url, anon_key, path, method="GET", payload=None, access_token=None, timeout=12.0):
    if not base_url or not anon_key:
        return False, None, "لم يتم إعداد Supabase."
    headers = {"apikey": anon_key, "Content-Type": "application/json"}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(base_url.rstrip("/") + path, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read()
            result = json.loads(raw.decode("utf-8")) if raw else {}
            return True, result, ""
    except HTTPError as exc:
        messages = {
            400: "بيانات الدخول غير صحيحة أو البريد لم يتم تأكيده.",
            401: "انتهت جلسة الدخول أو بيانات الدخول غير صحيحة. سجّل الدخول مجدداً.",
            403: "لا تسمح سياسات قاعدة البيانات بهذا الإجراء.",
            409: "هذا البريد مسجل مسبقاً.",
        }
        return False, None, messages.get(exc.code, f"رفض Supabase الطلب (HTTP {exc.code}).")
    except (URLError, TimeoutError, OSError, ValueError):
        return False, None, "تعذر الاتصال بخدمة Supabase."

def signup(base_url, anon_key, email, password):
    return _call(base_url, anon_key, "/auth/v1/signup", "POST", {"email": email, "password": password})

def signin(base_url, anon_key, email, password):
    return _call(base_url, anon_key, "/auth/v1/token?grant_type=password", "POST", {"email": email, "password": password})

def current_user(base_url, anon_key, access_token):
    return _call(base_url, anon_key, "/auth/v1/user", "GET", access_token=access_token)

def active_membership(base_url, anon_key, access_token, user_id):
    query = ("/rest/v1/subscription_memberships?select=plan_code,starts_at,expires_at,status"
             f"&user_id=eq.{user_id}&status=eq.ACTIVE&limit=1")
    ok, rows, message = _call(base_url, anon_key, query, "GET", access_token=access_token)
    if not ok:
        return False, None, message
    if not isinstance(rows, list) or not rows:
        return True, None, ""
    membership = rows[0]
    try:
        expiry = datetime.fromisoformat(str(membership["expires_at"]).replace("Z", "+00:00"))
        start = datetime.fromisoformat(str(membership["starts_at"]).replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        if expiry <= now or start > now:
            return True, None, ""
    except (KeyError, TypeError, ValueError):
        return True, None, ""
    return True, membership, ""
