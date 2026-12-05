from __future__ import annotations

import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


TX_PATTERNS = {
    "Bitcoin Mainnet": re.compile(r"^[0-9a-fA-F]{64}$"),
    "Ethereum ERC-20": re.compile(r"^0x[0-9a-fA-F]{64}$"),
    "BNB Smart Chain BEP-20": re.compile(r"^0x[0-9a-fA-F]{64}$"),
    "Solana SPL": re.compile(r"^[1-9A-HJ-NP-Za-km-z]{80,90}$"),
}

EXPLORER_URLS = {
    "Bitcoin Mainnet": "https://mempool.space/tx/{txid}",
    "Ethereum ERC-20": "https://etherscan.io/tx/{txid}",
    "BNB Smart Chain BEP-20": "https://bscscan.com/tx/{txid}",
    "Solana SPL": "https://explorer.solana.com/tx/{txid}",
}


def valid_transaction_hash(network: str, transaction_hash: str) -> bool:
    """Validate transaction-hash shape only; this does not prove on-chain payment."""
    pattern = TX_PATTERNS.get(network)
    return bool(pattern and pattern.fullmatch(str(transaction_hash or "").strip()))


def transaction_explorer_url(network: str, transaction_hash: str) -> str | None:
    template = EXPLORER_URLS.get(network)
    if not template or not valid_transaction_hash(network, transaction_hash):
        return None
    return template.format(txid=transaction_hash.strip())


def submit_subscription_request(
    supabase_url: str,
    anon_key: str,
    payload: dict,
    timeout: float = 12.0,
    access_token: str | None = None,
) -> tuple[bool, str]:
    """Insert a payment request using the public API key and the user's JWT.

    RLS binds the request to auth.uid(). Client roles cannot read or activate
    requests; subscription activation remains an admin review step.
    """
    if not supabase_url or not anon_key:
        return False, "لم يتم إعداد قاعدة بيانات الطلبات الدائمة."
    if not access_token:
        return False, "يجب تسجيل الدخول قبل إرسال طلب الاشتراك."
    endpoint = supabase_url.rstrip("/") + "/rest/v1/subscription_requests"
    request = Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "apikey": anon_key,
            "Authorization": f"Bearer {access_token or anon_key}",
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            if 200 <= int(response.status) < 300:
                return True, "تم تسجيل طلب الدفع للمراجعة اليدوية."
            return False, f"تعذر تسجيل الطلب (HTTP {response.status})."
    except HTTPError as exc:
        # Do not surface raw provider responses, which may include schema details.
        return False, f"رفضت قاعدة بيانات الطلبات الطلب (HTTP {exc.code}). تحقق من إعداد الجدول والسياسات."
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        return False, f"تعذر الوصول إلى قاعدة بيانات الطلبات: {type(exc).__name__}."
