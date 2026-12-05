from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh

from tradin_intel.config import ROOT, env_settings
from tradin_intel.trade_plan import is_trade_plan_fresh

LOG = logging.getLogger("tradin-dashboard")

st.set_page_config(
    page_title="Tradin Market Intel | Market Intelligence Desk",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _apply_streamlit_secrets() -> None:
    """Map Streamlit Cloud secrets to the project's environment-based config."""
    names = (
        "TWELVE_DATA_API_KEY", "FINNHUB_API_KEY", "TWELVE_DATA_MAX_SYMBOLS",
        "ENABLE_MT5", "MT5_PATH", "MT5_POLL_INTERVAL_SECONDS", "DATABASE_PATH",
        "STALE_AFTER_SECONDS", "SIGNAL_MIN_HISTORY_SECONDS", "RISK_FRACTION",
        "COST_RESERVE_FRACTION", "AUTO_START_ENGINE", "CLOUD_MODE", "CONFIG_PATH",
    )
    try:
        secrets = st.secrets
        for name in names:
            value = secrets.get(name)
            if value is not None and str(value).strip():
                os.environ[name] = str(value)
    except Exception:
        LOG.debug("Streamlit secrets are not configured", exc_info=True)


@st.cache_resource(show_spinner=False)
def _start_engine_once() -> dict[str, Any]:
    """Start one read-only market-data worker for this Streamlit process."""
    state: dict[str, Any] = {"status": "STARTING", "error": None, "thread": None}

    def runner() -> None:
        try:
            from tradin_intel.engine import main as engine_main
            state["status"] = "RUNNING"
            asyncio.run(engine_main())
            state["status"] = "STOPPED"
        except Exception as exc:  # pragma: no cover - exercised in hosted runtime
            state["status"] = "ERROR"
            state["error"] = f"{type(exc).__name__}: {exc}"
            LOG.exception("Market-data engine stopped unexpectedly")

    thread = threading.Thread(target=runner, name="tradin-market-engine", daemon=True)
    state["thread"] = thread
    thread.start()
    return state


def _database_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (ROOT / path).resolve()


def _read_dashboard_data(db_path: Path) -> tuple[list[dict], list[dict], list[dict]]:
    """Read a bounded snapshot; the dashboard never writes to the trading database."""
    if not db_path.exists():
        return [], [], []
    conn = sqlite3.connect(db_path, timeout=3.0)
    conn.row_factory = sqlite3.Row
    try:
        signals = [json.loads(row[0]) for row in conn.execute(
            "SELECT payload FROM latest_signals ORDER BY symbol"
        ).fetchall()]
        health = [dict(row) for row in conn.execute(
            "SELECT source, updated_ts, status, detail FROM source_health ORDER BY source"
        ).fetchall()]
        ticks = [dict(row) for row in conn.execute(
            "SELECT received_ts, symbol, source, bid, ask, last, price "
            "FROM ticks ORDER BY received_ts DESC LIMIT 1500"
        ).fetchall()]
        return signals, health, ticks
    finally:
        conn.close()


def _status_label(value: str | None) -> str:
    return (value or "UNKNOWN").replace("_", " ").title()


_apply_streamlit_secrets()
CLOUD_MODE = os.getenv("CLOUD_MODE", "0").strip() == "1"
if CLOUD_MODE:
    os.environ["ENABLE_MT5"] = "0"
    os.environ.setdefault("CONFIG_PATH", "config.cloud.json")

env = env_settings()
AUTO_START_ENGINE = os.getenv("AUTO_START_ENGINE", "0").strip() == "1"
engine_state = _start_engine_once() if AUTO_START_ENGINE else None
DB_PATH = _database_path(env["database_path"])
REFRESH_MS = 5000 if CLOUD_MODE else 2000

st.markdown(
    """
    <style>
    .block-container {padding-top: 1.35rem; padding-bottom: 2.5rem; max-width: 1500px;}
    [data-testid="stMetric"] {background: rgba(128,128,128,.07); border: 1px solid rgba(128,128,128,.18); padding: .8rem 1rem; border-radius: 12px;}
    [data-testid="stSidebar"] {border-right: 1px solid rgba(128,128,128,.18);}
    .muted {opacity: .72; font-size: .88rem;}
    </style>
    """,
    unsafe_allow_html=True,
)

st_autorefresh(interval=REFRESH_MS, key="market-intel-refresh")

head_left, head_right = st.columns([3, 1])
with head_left:
    st.title("Tradin Market Intel")
    st.caption("لوحة استخبارات السوق والتحليل الكمي — إعداد وتطوير محمد مهدي «السوري»")
with head_right:
    st.metric("وضع التشغيل", "مراقبة سحابية" if CLOUD_MODE else "محلي / مخصص", "قراءة فقط")

with st.sidebar:
    st.subheader("مركز التحكم")
    st.caption("Market Intelligence Desk · v2.1")
    st.write("**نوع البيئة:**", "Cloud Demo" if CLOUD_MODE else "Local / Custom")
    st.write("**محرك البيانات:**", (engine_state or {}).get("status", "خارجي / غير مفعّل"))
    st.write("**تحديث الواجهة:**", f"كل {REFRESH_MS // 1000} ثوانٍ")
    st.divider()
    if st.button("تحديث البيانات الآن", use_container_width=True):
        st.rerun()
    st.caption("التحديث يعيد قراءة أحدث لقطة محفوظة؛ لا يفرض على مزود السوق إرسال tick جديد.")
    st.divider()
    st.markdown("**روابط المشروع**")
    st.markdown("[GitHub Repository](https://github.com/n313s/tradin-market-intel)")
    st.markdown("[Streamlit Community Cloud](https://share.streamlit.io/)")

if CLOUD_MODE:
    st.info(
        "هذه نسخة عامة تجريبية تعتمد على أسعار Binance Spot العامة (BTCUSDT وETHUSDT وSOLUSDT). "
        "لا تتصل بحساب Tradin أو MT5، ولا تصدر خطة تنفيذ وسيط. قد تتوقف البيانات عند سكون التطبيق، "
        "وقد لا يبقى سجل SQLite بعد إعادة تشغيل الاستضافة.",
        icon="☁️",
    )

if engine_state:
    if engine_state["status"] == "ERROR":
        st.error(f"تعذّر تشغيل محرك البيانات: {engine_state['error']}")
    elif engine_state["status"] == "STOPPED":
        st.warning("توقف محرك البيانات. راجع سجلات التطبيق وإعدادات مزود البيانات.")
    else:
        st.caption(f"حالة محرك البيانات داخل عملية التطبيق: {engine_state['status']}")
elif not AUTO_START_ENGINE:
    st.warning(
        "المحرك غير مُدار من الواجهة. محلياً شغّل python -m tradin_intel.engine في نافذة منفصلة، "
        "أو فعّل AUTO_START_ENGINE=1 ضمن إعدادات الاستضافة."
    )

try:
    signals, health, ticks = _read_dashboard_data(DB_PATH)
except (sqlite3.Error, OSError, json.JSONDecodeError) as exc:
    st.error(f"تعذرت قراءة قاعدة بيانات السوق: {type(exc).__name__}: {exc}")
    signals, health, ticks = [], [], []

if not DB_PATH.exists():
    st.warning("لم تُنشأ قاعدة البيانات بعد. عند اتصال مزود السوق سيبدأ المحرك بإنشاء السجل تلقائياً.")

st.subheader("نظرة عامة على السوق")
if signals:
    market_df = pd.DataFrame(signals)
    preferred = [
        "symbol", "asset_class", "signal", "directional_score", "agreement_index",
        "conviction_index", "reference_price", "reference_source", "quote_age_ms",
        "active_sources", "active_groups", "directional_groups", "history_seconds",
        "return_30s_bps", "return_180s_bps", "ema_gap_bps", "rsi_14",
        "volatility_60s_bps", "risk_note",
    ]
    visible_cols = [column for column in preferred if column in market_df.columns]
    st.dataframe(market_df[visible_cols], use_container_width=True, hide_index=True)

    symbols = sorted(str(item.get("symbol")) for item in signals if item.get("symbol"))
    chosen_symbol = st.selectbox("الأداة محل التحليل", symbols, key="selected-market-symbol")
    row = next(item for item in signals if item.get("symbol") == chosen_symbol)

    tabs = st.tabs(["تحليل الرمز", "الخطة والمخاطر", "مصادر البيانات", "التوثيق"])
    with tabs[0]:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("حالة السوق", _status_label(row.get("signal")))
        c2.metric("النتيجة الاتجاهية", f"{float(row.get('directional_score') or 0):.1f} / 100")
        c3.metric("اتفاق المصادر", f"{float(row.get('agreement_index') or 0):.1f}%")
        c4.metric("مؤشر الاقتناع", f"{float(row.get('conviction_index') or 0):.1f} / 100")

        p1, p2, p3 = st.columns(3)
        p1.metric("السعر المرجعي", f"{row.get('reference_price') or '—'}")
        p2.metric("المصدر المرجعي", str(row.get("reference_source") or "—").upper())
        p3.metric("عمر السعر", f"{row.get('quote_age_ms') or '—'} ms")

        st.markdown("**حركة السعر المسجلة**")
        price_rows = [item for item in ticks if item.get("symbol") == chosen_symbol and item.get("price") is not None]
        if price_rows:
            chart_df = pd.DataFrame(price_rows).sort_values("received_ts")
            chart_df["time"] = pd.to_datetime(chart_df["received_ts"], unit="s", utc=True)
            chart_df = chart_df.drop_duplicates(subset=["time", "source"], keep="last")
            st.line_chart(chart_df.set_index("time")["price"], height=280, use_container_width=True)
            st.caption("الرسم مبني على آخر 1,500 tick محفوظة في قاعدة البيانات، وليس على شموع تداول مكتملة.")
        else:
            st.info("لا توجد نقاط سعر كافية لعرض الرسم حالياً.")
        if row.get("interpretation"):
            st.caption(row["interpretation"])

    with tabs[1]:
        plan = row.get("trade_plan") or {"status": "WAIT", "action": "NO_TRADE", "reason": "لا توجد خطة محفوظة."}
        plan_fresh = is_trade_plan_fresh(plan, row.get("updated_ts"), now=time.time())
        if plan.get("status") == "CANDIDATE" and plan_fresh:
            st.success("خطة مرشحة حديثة اجتازت بوابات البرنامج — لا يتم إرسال أي أمر من هذه الواجهة.")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("الاتجاه", plan.get("action", "—"))
            m2.metric("احتمال تصنيف الاتجاه*", f"{float(plan.get('probability') or 0) * 100:.1f}%")
            m3.metric("حجم اللوت المحسوب", plan.get("lot", "—"))
            m4.metric("صلاحية اللقطة", "3 ثوانٍ")
            levels = pd.DataFrame([{
                "الدخول": plan.get("entry"), "وقف الخسارة": plan.get("stop_loss"),
                "جني الربح": plan.get("take_profit"), "المخاطرة النقدية": plan.get("risk_cash"),
                "المخاطرة %": plan.get("risk_pct"), "الهامش التقديري": plan.get("estimated_margin"),
                "العائد/المخاطرة": plan.get("reward_risk"),
            }])
            st.dataframe(levels, use_container_width=True, hide_index=True)
            st.warning(
                "*هذا احتمال تصنيف اتجاه السعر عند أفق النموذج، وليس احتمال ربح الصفقة. "
                "يجب إعادة فحص السعر والتكاليف ومستويات SL/TP يدوياً. لا يوجد زر إرسال أمر أو تنفيذ آلي.",
                icon="⚠️",
            )
            st.markdown("**قائمة التحقق قبل أي قرار يدوي**")
            st.checkbox("راجعت Bid/Ask الحاليين والسبريد لدى الوسيط", key=f"check-quote-{chosen_symbol}")
            st.checkbox("تحققت من وقف الخسارة والهدف وحجم العقد في منصة الوسيط", key=f"check-risk-{chosen_symbol}")
            st.checkbox("تأكدت من عدم وجود صفقة/أمر متعارض ومن ملاءمة القرار للمخاطر", key=f"check-exposure-{chosen_symbol}")
        else:
            reason = plan.get("reason", "WAIT")
            if plan.get("status") == "CANDIDATE":
                st.error("انتهت صلاحية الخطة المرشحة؛ تجاهل السعر واللوت ومستوياتها.")
            else:
                st.info(f"لا توجد صفقة مرشحة حالياً: {reason}")
            diagnostics = plan.get("diagnostics") or {}
            if diagnostics:
                with st.expander("تفاصيل بوابات التحقق"):
                    st.json(diagnostics)

        predictions = row.get("ai_predictions") or {}
        st.markdown("**حالة نماذج التعلم الآلي**")
        if predictions:
            pred_rows = []
            for horizon, pred in predictions.items():
                pred_rows.append({
                    "الأفق (ثانية)": horizon,
                    "بيع %": round(float(pred.get("sell_probability", 0)) * 100, 2),
                    "انتظار %": round(float(pred.get("hold_probability", 0)) * 100, 2),
                    "شراء %": round(float(pred.get("buy_probability", 0)) * 100, 2),
                    "Brier خارج العينة": pred.get("holdout_brier"),
                    "ECE": pred.get("holdout_ece"),
                    "الدقة الاتجاهية": pred.get("directional_precision"),
                    "الحالة": pred.get("model_status"),
                })
            st.dataframe(pd.DataFrame(pred_rows), use_container_width=True, hide_index=True)
        else:
            st.caption("لا يوجد نموذج مدرّب ومعتمد. لا تستبدل هذه الحالة بتوقع تخميني.")

    with tabs[2]:
        st.markdown("**صحة مزودي البيانات**")
        if health:
            health_df = pd.DataFrame(health)
            health_df["آخر تحديث UTC"] = pd.to_datetime(health_df["updated_ts"], unit="s", utc=True)
            st.dataframe(health_df.drop(columns=["updated_ts"]), use_container_width=True, hide_index=True)
        else:
            st.info("لا توجد تقارير اتصال بعد.")
        st.markdown("**تفاصيل المصادر للرمز المحدد**")
        source_rows = row.get("sources") or []
        if source_rows:
            st.dataframe(pd.DataFrame(source_rows), use_container_width=True, hide_index=True)
        else:
            st.caption("لا توجد تفاصيل مصادر متاحة.")

    with tabs[3]:
        st.markdown("**ملف تصدير لقطة السوق**")
        csv_bytes = market_df.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            "تنزيل ملخص السوق CSV", data=csv_bytes,
            file_name="tradin_market_snapshot.csv", mime="text/csv",
            use_container_width=True,
        )
        st.caption("التصدير يحتوي آخر لقطة من الإشارات المحفوظة فقط، ولا يشمل مفاتيح API أو بيانات دخول وسيط.")
else:
    st.info("بانتظار وصول أول تدفقات أسعار وحفظ أول لقطة في قاعدة البيانات.")

st.divider()
footer_left, footer_right = st.columns([3, 1])
with footer_left:
    st.caption(
        "Tradin Market Intel أداة تجريبية للمراقبة والتحليل الكمي. لا تضمن الربح، "
        "ولا ترسل أوامر تداول. البيانات العامة ليست بديلاً عن أسعار الوسيط أو سياق الحساب."
    )
with footer_right:
    st.caption("Read-only · No order execution")
