from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import threading
import time
from pathlib import Path

import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh

from tradin_intel.config import ROOT, env_settings
from tradin_intel.donations import DONATION_WALLETS
from tradin_intel.trade_plan import is_trade_plan_fresh

LOG = logging.getLogger("tradin-dashboard")
st.set_page_config(page_title="Tradin Market Intel", page_icon="📊", layout="wide")


def apply_secrets() -> None:
    names = (
        "CLOUD_MODE", "AUTO_START_ENGINE", "ENABLE_MT5", "CONFIG_PATH",
        "DATABASE_PATH", "STALE_AFTER_SECONDS", "SIGNAL_MIN_HISTORY_SECONDS",
        "TWELVE_DATA_API_KEY", "FINNHUB_API_KEY", "TWELVE_DATA_MAX_SYMBOLS",
        "MT5_PATH", "MT5_POLL_INTERVAL_SECONDS", "RISK_FRACTION", "COST_RESERVE_FRACTION",
    )
    try:
        for name in names:
            value = st.secrets.get(name)
            if value is not None and str(value).strip():
                os.environ[name] = str(value)
    except Exception:
        pass


apply_secrets()
CLOUD_MODE = os.getenv("CLOUD_MODE", "1").strip() == "1"
if CLOUD_MODE:
    os.environ["ENABLE_MT5"] = "0"
    os.environ.setdefault("CONFIG_PATH", "config.cloud.json")
    os.environ.setdefault("AUTO_START_ENGINE", "1")
AUTO_START_ENGINE = os.getenv("AUTO_START_ENGINE", "1" if CLOUD_MODE else "0").strip() == "1"
ENV = env_settings()


@st.cache_resource(show_spinner=False)
def start_engine_once() -> dict:
    state = {"status": "STARTING", "error": None, "started_at": time.time()}

    def run() -> None:
        try:
            from tradin_intel.engine import main as engine_main
            state["status"] = "RUNNING"
            asyncio.run(engine_main())
            state["status"] = "STOPPED"
        except Exception as exc:
            state["status"] = "ERROR"
            state["error"] = f"{type(exc).__name__}: {exc}"
            LOG.exception("Market engine stopped")

    thread = threading.Thread(target=run, name="tradin-market-engine", daemon=True)
    state["thread"] = thread
    thread.start()
    return state


def read_database(db_path: Path):
    if not db_path.exists():
        return [], [], [], None
    conn = None
    try:
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=3)
        conn.row_factory = sqlite3.Row
        signals = [json.loads(x[0]) for x in conn.execute("SELECT payload FROM latest_signals ORDER BY symbol")]
        health = [dict(x) for x in conn.execute("SELECT * FROM source_health ORDER BY source")]
        ticks = [dict(x) for x in conn.execute("SELECT * FROM ticks ORDER BY received_ts DESC LIMIT 500")]
        return signals, health, ticks, None
    except (sqlite3.Error, json.JSONDecodeError, OSError) as exc:
        return [], [], [], f"{type(exc).__name__}: {exc}"
    finally:
        if conn is not None:
            conn.close()


def fmt(value, digits=2, suffix=""):
    try:
        number = float(value)
        return "—" if pd.isna(number) else f"{number:,.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return "—"


def signal_text(value):
    return {
        "BULLISH_PRESSURE": "ضغط شرائي",
        "BEARISH_PRESSURE": "ضغط بيعي",
        "SOURCE_DISAGREEMENT": "تعارض المصادر",
        "NO_CONSENSUS": "لا يوجد توافق",
        "NO_LIVE_DATA": "لا توجد بيانات",
        "WARMING_UP": "جارٍ جمع التاريخ السعري",
        "LOW_DATA_QUALITY": "جودة البيانات منخفضة",
        "SINGLE_SOURCE_BULLISH": "ضغط شرائي — مصدر واحد",
        "SINGLE_SOURCE_BEARISH": "ضغط بيعي — مصدر واحد",
        "NEUTRAL_OR_MIXED": "محايد أو متباين",
        "NEUTRAL": "محايد",
    }.get(str(value), str(value or "غير معروف").replace("_", " "))


st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&display=swap');
      html, body, [class*="css"], .stApp {font-family:'IBM Plex Sans Arabic',sans-serif;}
      .stApp, section[data-testid="stSidebar"], .block-container {direction:rtl;text-align:right;}
      .stApp {background:radial-gradient(circle at 85% 0%,rgba(27,91,124,.18),transparent 31%),#0b1220;}
      section[data-testid="stSidebar"] {background:#0e1929;border-left:1px solid rgba(148,163,184,.16);}
      .block-container {max-width:1500px;padding-top:1.25rem;}
      .hero {direction:rtl;border:1px solid rgba(148,163,184,.2);border-radius:18px;padding:22px 25px;margin-bottom:16px;background:linear-gradient(115deg,#10283c,#172339);}
      .kicker {color:#7dd3e5;font-size:.78rem;font-weight:700;letter-spacing:.08em;}
      .hero h1 {color:#f3f7fb;font-size:1.8rem;margin:.25rem 0;}
      .hero p {color:#b7c8d8;margin:0;}
      .pill {display:inline-block;margin:12px 5px 0 0;padding:4px 10px;border:1px solid #405269;border-radius:999px;color:#c6d4e1;font-size:.76rem;}
      div[data-testid="stMetric"] {background:rgba(19,34,53,.8);border:1px solid rgba(148,163,184,.18);border-radius:14px;padding:12px 14px;}
      div[data-testid="stMetricLabel"] {color:#9fb4c8;}
      div[data-testid="stMetricValue"] {color:#f4f8fc;}
      .section {color:#e6edf5;font-size:1.08rem;font-weight:700;margin:.4rem 0 .7rem;}
      footer {visibility:hidden;}
    </style>
    """,
    unsafe_allow_html=True,
)

refresh = st.sidebar.selectbox("تحديث اللوحة", [5, 10, 30, 60], index=1, format_func=lambda x: f"كل {x} ثوانٍ")
st_autorefresh(interval=refresh * 1000, key="market-refresh")
engine_state = start_engine_once() if AUTO_START_ENGINE else None
db_path = Path(ENV["database_path"])
if not db_path.is_absolute():
    db_path = (ROOT / db_path).resolve()

st.markdown(
    """
    <div class="hero">
      <div class="kicker">QUANTITATIVE MARKET INTELLIGENCE</div>
      <h1>Tradin Market Intel</h1>
      <p>مركز استخبارات الأسواق — متابعة الأسعار والمؤشرات الكمية ومخرجات النماذج في لوحة واحدة</p>
      <span class="pill">الإصدار 2.2</span>
      <span class="pill">مراقبة وتحليل</span>
      <span class="pill">لا تنفيذ آلي للأوامر</span>
    </div>
    """,
    unsafe_allow_html=True,
)

if CLOUD_MODE:
    st.warning(
        "الوضع السحابي يستخدم بيانات السوق العامة فقط: لا يوجد اتصال بحساب Tradin أو MT5 ولا تنفيذ صفقات. "
        "قد يدخل التطبيق المجاني في السكون عند غياب الزيارات، كما أن قاعدة SQLite المحلية ليست تخزيناً دائماً."
    )
if engine_state:
    if engine_state["status"] == "ERROR":
        st.error(f"توقف محرك البيانات: {engine_state['error']}")
    elif engine_state["status"] == "RUNNING":
        st.success("محرك جمع البيانات يعمل داخل التطبيق.")
    else:
        st.info(f"حالة المحرك: {engine_state['status']}")
elif not AUTO_START_ENGINE:
    st.info("المحرك غير مشغّل تلقائياً. شغّل python -m tradin_intel.engine في نافذة منفصلة.")

signals, health, ticks, db_error = read_database(db_path)
if db_error:
    st.error(f"تعذر قراءة قاعدة البيانات: {db_error}")
if not signals:
    st.info("بانتظار أول تحديثات الأسعار. تحقق من مزود البيانات وحالة المحرك.")

live_quotes = [
    x for x in signals
    if x.get("reference_price") is not None and x.get("quote_age_ms") is not None
]
freshest_quote_age_ms = min(
    (float(x["quote_age_ms"]) for x in live_quotes), default=None
)
connected = sum(str(x.get("status", "")).upper() in {"CONNECTED", "CONNECTED_REST_POLL", "RUNNING", "OK"} for x in health)
failed = sum(str(x.get("status", "")).upper() in {"ERROR", "FAILED", "DISCONNECTED"} for x in health)
metrics = st.columns(4)
metrics[0].metric("الأدوات", len(signals))
metrics[1].metric("المصادر المتصلة", connected)
metrics[2].metric("المصادر المتعثرة", failed)
metrics[3].metric(
    "عمر أحدث سعر",
    f"{freshest_quote_age_ms:,.0f} ms" if freshest_quote_age_ms is not None else "لا توجد أسعار حية",
)

overview, detail, sources, tape, about = st.tabs(["نظرة عامة", "تحليل الأداة", "مصادر البيانات", "شريط الأسعار", "عن المشروع"])

with overview:
    st.markdown('<div class="section">ملخص السوق</div>', unsafe_allow_html=True)
    if signals:
        frame = pd.DataFrame([{
            "الأداة": x.get("symbol"), "الفئة": x.get("asset_class"),
            "الحالة": signal_text(x.get("signal")), "السعر": x.get("reference_price"),
            "المصدر": x.get("reference_source"),
            "درجة الاتجاه": x.get("directional_score") if x.get("reference_price") is not None else None,
            "توافق المصادر %": x.get("agreement_index") if x.get("reference_price") is not None else None,
            "المصادر": x.get("active_sources"),
            "المجموعات المستقلة": x.get("active_groups"),
            "عمر السعر ms": x.get("quote_age_ms") if x.get("reference_price") is not None else None,
        } for x in signals])
        st.dataframe(frame, use_container_width=True, hide_index=True)
        st.download_button("تنزيل ملخص CSV", frame.to_csv(index=False).encode("utf-8-sig"),
                           file_name="tradin_market_overview.csv", mime="text/csv")
    st.markdown('<div class="section">حالة الخطط</div>', unsafe_allow_html=True)
    if signals:
        plans = []
        for x in signals:
            plan = x.get("trade_plan") or {}
            fresh = is_trade_plan_fresh(plan, x.get("updated_ts"), now=time.time())
            plans.append({
                "الأداة": x.get("symbol"),
                "الحالة": "مرشح صالح زمنياً" if fresh else ("WAIT" if plan.get("status") != "CANDIDATE" else "منتهي"),
                "الإجراء": plan.get("action", "NO_TRADE"),
                "السبب": plan.get("reason", "لا توجد خطة"),
            })
        st.dataframe(pd.DataFrame(plans), use_container_width=True, hide_index=True)
    st.caption("تظهر WAIT عندما لا تتحقق بوابات البيانات أو توافق المصادر أو صلاحية النموذج أو سياق الوسيط.")

with detail:
    if signals:
        names = sorted(str(x.get("symbol")) for x in signals)
        selected = st.selectbox("اختر الأداة", names, key="detail-symbol")
        x = next(row for row in signals if row.get("symbol") == selected)
        a, b, c, d = st.columns(4)
        has_live_quote = x.get("reference_price") is not None and x.get("reference_source") is not None
        a.metric("حالة السوق", signal_text(x.get("signal")))
        b.metric("درجة الاتجاه", fmt(x.get("directional_score") if has_live_quote else None, 1, " / 100"))
        c.metric("توافق المصادر", fmt(x.get("agreement_index") if has_live_quote else None, 1, "%"))
        d.metric("مؤشر الاقتناع", fmt(x.get("conviction_index") if has_live_quote else None, 1, " / 100"))
        features = x.get("features") or {}
        a, b, c, d = st.columns(4)
        a.metric("العائد 30ث", fmt(features.get("return_30s_bps"), 2, " bps"))
        b.metric("العائد 180ث", fmt(features.get("return_180s_bps"), 2, " bps"))
        c.metric("RSI 14 (عينة سعر)", fmt(features.get("rsi_14"), 1))
        d.metric("تقلب 60ث", fmt(features.get("volatility_60s_bps"), 3, " bps"))
        st.caption("RSI 14 وفرق EMA محسوبان على عينات السعر الواردة، لا على شموع 1 دقيقة. تقلب 60 ثانية لا يظهر إلا عند توافر تغطية زمنية كافية. هذه مؤشرات وصفية وليست إشارة مؤكدة.")
        sample = [row for row in ticks if row.get("symbol") == selected and row.get("price") is not None]
        if sample:
            chart = pd.DataFrame(sample)
            chart["وقت UTC"] = pd.to_datetime(chart["received_ts"], unit="s", utc=True)
            chart = chart.sort_values("وقت UTC").pivot_table(index="وقت UTC", columns="source", values="price", aggfunc="last")
            st.markdown('<div class="section">تطور السعر المستلم</div>', unsafe_allow_html=True)
            st.line_chart(chart, use_container_width=True, height=270)
        plan = x.get("trade_plan") or {"status": "WAIT", "reason": "لم تصل خطة"}
        fresh = is_trade_plan_fresh(plan, x.get("updated_ts"), now=time.time())
        st.markdown('<div class="section">الخطة المرشحة ومخاطرها</div>', unsafe_allow_html=True)
        if fresh:
            a, b, c, d = st.columns(4)
            a.metric("الاتجاه", plan.get("action", "—"))
            b.metric("احتمال اتجاه النموذج", fmt(float(plan.get("probability", 0)) * 100, 1, "%"))
            c.metric("الأفق الأقصى", f"{plan.get('time_stop_seconds', plan.get('holding_seconds'))} ثانية")
            d.metric("اللوت", plan.get("lot"))
            st.dataframe(pd.DataFrame([{
                "الدخول": plan.get("entry"), "وقف الخسارة": plan.get("stop_loss"),
                "جني الربح": plan.get("take_profit"), "المخاطرة النقدية": plan.get("risk_cash"),
                "المخاطرة %": plan.get("risk_pct"), "الهامش": plan.get("estimated_margin"),
                "العائد/المخاطرة": plan.get("reward_risk"),
            }]), use_container_width=True, hide_index=True)
            st.warning("احتمال النموذج يقيس اتجاه السعر عند الأفق الزمني، وليس احتمال ربح الصفقة. هذه خطة قراءة فقط ولا ترسل أمراً؛ أعد فحص السعر والحجم قبل أي قرار يدوي.")
        else:
            st.info(f"لا توجد صفقة مؤهلة حالياً: {plan.get('reason', 'WAIT')}")
            if plan.get("diagnostics"):
                with st.expander("تفاصيل الفحوص"):
                    st.json(plan["diagnostics"])
        predictions = x.get("ai_predictions") or {}
        st.markdown('<div class="section">نماذج الذكاء الاصطناعي</div>', unsafe_allow_html=True)
        if predictions:
            rows = [{
                "الأفق ثانية": horizon,
                "بيع %": round(float(pred.get("sell_probability", 0)) * 100, 2),
                "انتظار %": round(float(pred.get("hold_probability", 0)) * 100, 2),
                "شراء %": round(float(pred.get("buy_probability", 0)) * 100, 2),
                "Brier": pred.get("holdout_brier"), "ECE": pred.get("holdout_ece"),
                "الحالة": pred.get("model_status"),
            } for horizon, pred in predictions.items()]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("لا يوجد نموذج معتمد مدرب لهذا الرمز. لا يتم اختلاق احتمالات عند غياب النموذج.")
    else:
        st.info("لا توجد بيانات أداة بعد.")

with sources:
    st.markdown('<div class="section">صحة اتصالات مزودي البيانات</div>', unsafe_allow_html=True)
    if health:
        frame = pd.DataFrame(health)
        if "updated_ts" in frame:
            frame["آخر تحديث UTC"] = pd.to_datetime(frame["updated_ts"], unit="s", utc=True)
        st.dataframe(frame, use_container_width=True, hide_index=True)
    else:
        st.info("لم تصل حالة اتصال من المزودين بعد.")
    if signals:
        with st.expander("مصادر الأسعار لكل أداة"):
            selected = st.selectbox("الأداة", sorted(str(x.get("symbol")) for x in signals), key="source-symbol")
            rows = next(x for x in signals if x.get("symbol") == selected).get("sources") or []
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            else:
                st.caption("لا توجد تفاصيل مصادر لهذه اللقطة.")

with tape:
    st.markdown('<div class="section">آخر الأسعار المستلمة</div>', unsafe_allow_html=True)
    if ticks:
        frame = pd.DataFrame(ticks)
        frame["وقت UTC"] = pd.to_datetime(frame["received_ts"], unit="s", utc=True)
        cols = [x for x in ["وقت UTC", "symbol", "source", "bid", "ask", "last", "price", "volume"] if x in frame]
        frame = frame[cols]
        st.dataframe(frame, use_container_width=True, hide_index=True, height=410)
        st.download_button("تنزيل شريط الأسعار CSV", frame.to_csv(index=False).encode("utf-8-sig"),
                           file_name="tradin_price_tape.csv", mime="text/csv")
    else:
        st.info("لا توجد أسعار مخزنة حتى الآن.")

with about:
    st.markdown("### Tradin Market Intel v2.2")
    st.write("منصة تحليل كمي متعددة المصادر لعرض بيانات السوق والاتجاه والزخم ومخرجات النماذج وخطط المخاطر المرشحة.")
    st.write("تصميم وتطوير: محمد مهدي «السوري».")
    st.write("الوضع السحابي يستخدم أزواج Binance Spot العامة المحددة في config.cloud.json فقط. ولا يمثل أسعار الذهب أو الفوركس لدى Tradin.")
    st.write("لا يرسل المشروع أوامر تداول. نجاح الاختبارات لا يثبت دقة التنبؤ المستقبلية ولا ربحية أي استراتيجية.")
    st.write("تخزين Community Cloud المحلي مؤقت، والتطبيق المجاني يدخل السكون بعد 12 ساعة من غياب الزيارات.")
    st.markdown("#### الملكية الفكرية")
    st.write("حقوق النشر محفوظة © 2026–2027 لمحمد مهدي «السوري». الاطلاع العام على المستودع لا يمنح ترخيصاً ضمنياً بالتعديل أو إعادة النشر أو الاستغلال التجاري.")
    st.write("تخضع التعديلات وإنشاء الأعمال المشتقة وإعادة التوزيع والمقاطع التجارية لموافقة خطية مسبقة من صاحب الحقوق، مع حفظ النسبة والحقوق عند منح الإذن.")

st.divider()
st.markdown("## ادعم استمرار Tradin Market Intel")
st.write("ساهم اختيارياً في دعم صيانة المشروع وتطويره. التبرع ليس استثماراً أو شراءً ولا يمنح أي عائد أو منفعة مالية.")
st.caption("العناوين أدناه عامة ومقصود نشرها لاستقبال التبرعات. لا توجد مفاتيح خاصة أو عبارات استرداد داخل المستودع.")

for offset in range(0, len(DONATION_WALLETS), 2):
    columns = st.columns(2, gap="large")
    for column, wallet in zip(columns, DONATION_WALLETS[offset:offset + 2]):
        with column:
            with st.container(border=True):
                st.markdown(f"#### {wallet['title']}")
                st.caption(f"الأصل: {wallet['asset']}  ·  الشبكة: {wallet['network']}")
                st.code(wallet["address"], language=None)
                st.caption(wallet["notice"])
                if wallet["reference_url"]:
                    st.markdown(f"[{wallet['reference_label']}]({wallet['reference_url']})")

st.info("عنوانا Ethereum وBNB Smart Chain متطابقان عمداً؛ فكلاهما يستخدم صيغة عنوان EVM. لكن الشبكتين منفصلتان، والأرصدة وعقود USDT ليست مشتركة بينهما.")
st.warning("قبل التحويل، اختر الشبكة والرمز نفسيهما تماماً، وطابق عقد USDT المرجعي الظاهر في بطاقة الشبكة. على Solana تأكد من توفر حساب USDT المرتبط (ATA) أو أن أداة الإرسال تنشئه. ابدأ بتحويل اختباري صغير.")
st.caption("لا ترسل BTC إلى شبكات EVM، ولا USDT ERC-20 إلى BNB Smart Chain أو Solana، ولا ترسل SOL بدلاً من USDT. التحويلات الخاطئة قد تكون غير قابلة للاسترداد.")

st.divider()
st.markdown("## حقوق النشر والاستخدام والتعديل")
st.write("© 2026–2027 محمد مهدي «السوري» — جميع الحقوق محفوظة.")
st.write("يجوز الاطلاع على المشروع واستخدام واجهته العامة. لا يُمنح بموجب هذا الإتاحة ترخيص لنسخ الشيفرة أو تعديلها أو إنشاء نسخ مشتقة أو إعادة توزيعها أو بيعها أو تقديمها كخدمة تجارية.")
st.write("أي تعديل أو إعادة نشر أو استخدام تجاري يتطلب موافقة خطية مسبقة. عند منح الإذن، يجب إبقاء إشعار حقوق النشر ونسبة التصميم والتطوير لصاحب الحقوق.")
st.caption("Tradin Market Intel · واجهة تحليل ومراقبة فقط · لا تنفيذ صفقات آلياً ولا ضمان للربح.")
