from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit_autorefresh import st_autorefresh

from tradin_intel.config import ROOT, env_settings
from tradin_intel.donations import DONATION_WALLETS
from tradin_intel.trade_plan import is_trade_plan_fresh
from tradin_intel.visuals import build_3d_market_frame
from tradin_intel.permissions import check_permission
from tradin_intel.quality import format_price_ar
from tradin_intel.subscriptions import (
    submit_subscription_request,
    transaction_explorer_url,
    valid_transaction_hash,
)
from tradin_intel.supabase_auth import (
    active_membership,
    current_user,
    signin,
    signup,
)

LOG = logging.getLogger("tradin-dashboard")
st.set_page_config(page_title="Tradin | المالية — Tradin Finance", page_icon="📊", layout="wide")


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

# Resolve verified entitlements before rendering protected pages.
try:
    _subcfg = dict(st.secrets.get("subscription", {}))
except Exception:
    _subcfg = {}
_supabase_url = str(_subcfg.get("supabase_url", "")).strip()
_supabase_key = str(_subcfg.get("supabase_anon_key", "")).strip()
user_tier = "visitor"
_access_token = str(st.session_state.get("tradin_access_token", ""))
if _supabase_url and _supabase_key and _access_token:
    _auth_ok, _auth_data, _auth_message = current_user(_supabase_url, _supabase_key, _access_token)
    if _auth_ok and isinstance(_auth_data, dict) and _auth_data.get("id"):
        _member_ok, _member, _member_message = active_membership(
            _supabase_url, _supabase_key, _access_token, str(_auth_data["id"])
        )
        user_tier = str(_member.get("plan_code", "free")).lower() if _member_ok and _member else "free"
    else:
        st.session_state["tradin_access_token"] = ""
        st.session_state["tradin_auth_user"] = None
        user_tier = "visitor"
st.session_state["tradin_user_tier"] = user_tier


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
    return format_price_ar(value, suffix.strip(), digits)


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
        "WAIT": "⏱ انتظار (WAIT)",
        "NO_TRADE": "⏱ انتظار (WAIT)",
    }.get(str(value), str(value or "غير معروف").replace("_", " "))


st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&family=Tajawal:wght@400;500;600;700&family=Space+Grotesk:wght@400;500;600;700&display=swap');
      html,body,[class*="css"],.stApp{font-family:'Tajawal','IBM Plex Sans Arabic',sans-serif;}
      html,body,.stApp,section[data-testid="stSidebar"],.block-container{direction:rtl;text-align:right;}
      .stApp{background:#0B1220;color:#E2E8F0;}
      section[data-testid="stSidebar"]{background:#0B1220;border-left:1px solid rgba(148,163,184,.16);}
      .block-container{max-width:1760px;padding-top:1rem;padding-bottom:2.5rem;}
      .hero-3d{display:grid;grid-template-columns:minmax(0,1.8fr) minmax(150px,.45fr);align-items:center;gap:18px;overflow:hidden;direction:rtl;border:1px solid rgba(201,162,39,.24);border-radius:20px;padding:24px 28px;margin-bottom:18px;background:linear-gradient(120deg,#0B1220,#111D31);box-shadow:0 18px 48px rgba(0,0,0,.22);}
      .hero-copy{position:relative;z-index:2}.hero-kicker{color:#C9A227;font-size:.72rem;font-weight:700;letter-spacing:.12em;text-transform:uppercase;}
      .hero-3d h1{color:#F8FAFC;font-size:clamp(1.55rem,3vw,2.55rem);font-weight:700;margin:.35rem 0 .5rem;letter-spacing:-.025em;}
      .hero-3d p{color:#CBD5E1;font-size:1rem;max-width:820px;line-height:1.8;margin:0;}
      .hero-pills{display:flex;flex-wrap:wrap;gap:8px;margin-top:15px}.hero-pill{padding:6px 11px;border-radius:999px;border:1px solid rgba(148,163,184,.2);background:rgba(15,23,42,.55);color:#CBD5E1;font-size:.75rem;}
      .hero-stage{height:110px;position:relative;z-index:2;display:grid;place-items:center}.hero-core{width:86px;height:86px;border-radius:22px;display:grid;place-items:center;color:#C9A227;font-size:1.05rem;font-weight:700;letter-spacing:.04em;background:linear-gradient(145deg,#17243A,#0B1220);border:1px solid rgba(201,162,39,.38);box-shadow:0 12px 30px rgba(0,0,0,.25);}
      .section{color:#F1F5F9;font-size:1.08rem;font-weight:700;margin:.6rem 0 .8rem;}
      div[data-testid="stMetric"]{background:#111D31;border:1px solid rgba(148,163,184,.15);border-radius:14px;padding:13px 15px;box-shadow:0 8px 22px rgba(0,0,0,.14);}
      div[data-testid="stMetricLabel"]{color:#94A3B8}div[data-testid="stMetricValue"]{color:#F8FAFC;font-family:'Space Grotesk','IBM Plex Mono',monospace;direction:ltr;text-align:right;}
      .stTabs [data-baseweb="tab-list"]{gap:6px;border-bottom:1px solid rgba(148,163,184,.15);overflow-x:auto}.stTabs [data-baseweb="tab"]{height:44px;padding:0 13px;border-radius:10px 10px 0 0;background:#111D31;color:#CBD5E1;white-space:nowrap;}
      .stTabs [aria-selected="true"]{background:rgba(201,162,39,.10);color:#F8FAFC;border-bottom:2px solid #C9A227;}
      div[data-testid="stDataFrame"]{border:1px solid rgba(148,163,184,.17);border-radius:12px;overflow:hidden}.stButton>button,.stDownloadButton>button{border-radius:10px;border:1px solid rgba(201,162,39,.30);background:#17243A;color:#F8FAFC;}
      .stButton>button:hover,.stDownloadButton>button:hover{border-color:#C9A227;color:#fff}.sub-card{height:100%;padding:18px;border:1px solid rgba(201,162,39,.24);border-radius:15px;background:#111D31;}
      .sub-card h3{color:#F8FAFC;margin:0 0 9px;font-size:1.02rem}.sub-price{color:#C9A227;font-size:1.45rem;font-weight:700;margin:8px 0;font-family:'Space Grotesk',monospace;direction:ltr;}.sub-muted{color:#94A3B8;font-size:.84rem;line-height:1.7}.micro-label{color:#C9A227;font-weight:700;font-size:.72rem;letter-spacing:.1em;}
      code,[data-testid="stMetricValue"]{direction:ltr;unicode-bidi:embed;font-variant-numeric:tabular-nums}a{color:#C9A227;}
      @media(max-width:767px){.hero-3d{grid-template-columns:1fr;padding:18px}.hero-stage{display:none}.block-container{padding-left:.75rem;padding-right:.75rem}.stTabs [data-baseweb="tab"]{padding:0 9px;font-size:.82rem}}
      @media(min-width:1440px){.block-container{max-width:1920px}}@media(min-width:2560px){.block-container{max-width:2400px}div[data-testid="stMetric"]{padding:16px}}
      @media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important;scroll-behavior:auto!important}}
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
    <section class="hero-3d" aria-label="Tradin Finance dashboard">
      <div class="hero-copy">
        <div class="hero-kicker">TRADIN FINANCE · v2.4</div>
        <h1>Tradin | المالية</h1>
        <p>تحليل مالي عالمي، قرار أوضح، مخاطرة محسوبة. لوحة تحليل مالي ومراقبة بيانات؛ ليست نظام تداول آلياً ولا نصيحة استثمارية.</p>
        <div class="hero-pills">
          <span class="hero-pill">بيانات سوق عامة</span>
          <span class="hero-pill">تحليل كمي ومرئي</span>
          <span class="hero-pill">قراءة فقط · بلا تنفيذ أوامر</span>
        </div>
      </div>
      <div class="hero-stage" aria-hidden="true">
        <div class="hero-ring"></div><div class="hero-ring ring-two"></div><div class="hero-ring ring-three"></div>
        <div class="hero-core">TRADIN</div><div class="hero-spark"></div>
      </div>
    </section>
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

overview, detail, market3d, sources, tape, subscription, about = st.tabs([
    "الرئيسية", "التحليل المتقدم", "الأسواق والبيانات", "المؤشرات والمصادر",
    "سجل الأسعار", "العضوية", "الدعم والمعلومات"
])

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
            "جودة البيانات /100": x.get("data_quality_score"),
            "عمر السعر ms": x.get("quote_age_ms") if x.get("reference_price") is not None else None,
        } for x in signals])
        st.dataframe(frame, use_container_width=True, hide_index=True)
        if check_permission(user_tier, "limited_export"):
            st.download_button("تنزيل ملخص CSV", frame.head(10).to_csv(index=False).encode("utf-8-sig"),
                               file_name="tradin_finance_overview_limited.csv", mime="text/csv")
        else:
            st.caption("تصدير البيانات متاح بعد إنشاء حساب مجاني.");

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
    if check_permission(user_tier, "advanced_analysis"):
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
            st.metric("جودة البيانات", fmt(x.get("data_quality_score"), 1, " / 100"), delta=x.get("data_quality_status"))
            updated_value = x.get("updated_ts")
            if updated_value:
                updated_text = pd.to_datetime(updated_value, unit="s", utc=True).strftime("%Y-%m-%d %H:%M:%S UTC")
                st.caption(f"آخر تحديث للبيانات: {updated_text} · المصدر المرجعي: {x.get('reference_source') or 'غير متاح'}")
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


    else:
        st.info("التحليل المتقدم متاح للمشتركين في Starter وما فوق. أنشئ حساباً مجانياً أو راجع صفحة العضوية لمعرفة الباقات.")

with market3d:
    st.markdown('<div class="section">المشهد الكمي ثلاثي الأبعاد</div>', unsafe_allow_html=True)
    st.caption("المحاور: X الزمن، Y تغير السعر النسبي، Z التقلب. اللون يعكس الزخم المرصود، وليس التنبؤ.")
    if signals:
        symbol_3d = st.selectbox("الأداة في المشهد", sorted(str(row.get("symbol")) for row in signals), key="market-3d-symbol")
        mode = st.radio("طريقة العرض", ["ثلاثي الأبعاد", "ثنائي الأبعاد خفيف"], horizontal=True, key="market-chart-mode")
        if "tradin_camera_alt" not in st.session_state:
            st.session_state["tradin_camera_alt"] = False
        rotate_col, reset_col = st.columns(2)
        if rotate_col.button("تغيير زاوية العرض", use_container_width=True):
            st.session_state["tradin_camera_alt"] = not st.session_state["tradin_camera_alt"]
        if reset_col.button("إعادة ضبط العرض", use_container_width=True):
            st.session_state["tradin_camera_alt"] = False
        frame_3d = build_3d_market_frame(ticks, symbol_3d, limit=180)
        if not frame_3d.empty:
            colors = frame_3d["momentum_bps"].tolist()
            custom = frame_3d[["price", "momentum_bps", "rolling_volatility_bps"]].to_numpy()
            if mode == "ثنائي الأبعاد خفيف":
                figure = go.Figure(data=[go.Scatter(
                    x=frame_3d["elapsed_seconds"], y=frame_3d["relative_price_bps"],
                    mode="lines+markers", marker={"size":7,"color":colors,"colorscale":"RdYlGn","showscale":True},
                    line={"width":2}, customdata=custom,
                    hovertemplate="الزمن: %{x:.0f} ثانية<br>التغير النسبي: %{y:.2f} bps<br>السعر: %{customdata[0]:,.6f}<extra></extra>",
                    name=symbol_3d,
                )])
                figure.update_layout(template="plotly_dark",height=430,margin={"l":0,"r":0,"t":20,"b":0},
                    paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(11,18,32,.6)",
                    xaxis_title="الزمن · ثانية",yaxis_title="تغير السعر النسبي · bps")
            else:
                eye = {"x":1.65,"y":1.55,"z":1.15}
                if st.session_state["tradin_camera_alt"]:
                    eye = {"x":1.15,"y":1.9,"z":1.35}
                figure = go.Figure(data=[go.Scatter3d(
                    x=frame_3d["elapsed_seconds"],y=frame_3d["relative_price_bps"],z=frame_3d["rolling_volatility_bps"],
                    mode="lines+markers",line={"width":5,"color":colors,"colorscale":"RdYlGn","showscale":False},
                    marker={"size":4,"color":colors,"colorscale":"RdYlGn","showscale":True,"colorbar":{"title":"الزخم · bps","thickness":12}},
                    customdata=custom,hovertemplate="الزمن: %{x:.0f} ثانية<br>التغير النسبي: %{y:.2f} bps<br>التقلب: %{z:.3f} bps<br>السعر: %{customdata[0]:,.6f}<extra></extra>",
                    name=symbol_3d,
                )])
                figure.update_layout(template="plotly_dark",height=570,margin={"l":0,"r":0,"t":20,"b":0},
                    paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(11,18,32,.5)",
                    scene={"xaxis":{"title":"الزمن · ثانية"},"yaxis":{"title":"تغير السعر النسبي · bps"},
                           "zaxis":{"title":"التقلب المتحرك · bps"},"camera":{"eye":eye},"aspectmode":"cube"},showlegend=False)
            st.plotly_chart(figure,use_container_width=True,theme=None,
                config={"displaylogo":False,"scrollZoom":True,"responsive":True,
                        "modeBarButtonsToAdd":["resetCameraDefault"] if mode != "ثنائي الأبعاد خفيف" else []})
            last = frame_3d.iloc[-1]
            a,b,c = st.columns(3)
            a.metric("آخر سعر مرصود",fmt(last["price"],6))
            b.metric("التغير النسبي المرصود",fmt(last["relative_price_bps"],2," bps"))
            c.metric("التقلب المتحرك المرصود",fmt(last["rolling_volatility_bps"],3," bps"))
            st.caption("رؤية وصفية لآخر 180 عينة كحد أقصى. لا تُستكمل الفجوات اصطناعياً. اختر العرض الثنائي للأجهزة الأبطأ أو عند تفضيل تقليل الحركة.")
        else:
            st.info("لا توجد عينات كافية لبناء الرسم. يلزم وصول 3 أسعار صحيحة على الأقل.")
    else:
        st.info("تظهر بيانات الرسم عند وصول أسعار حقيقية من مصدر موصل.")
with sources:
    st.markdown('<div class="section">صحة اتصالات مزودي البيانات</div>', unsafe_allow_html=True)
    st.caption("تُعرض حالة المصدر وعمر آخر سعر. بيانات Binance Spot العامة ليست ترخيصاً تلقائياً لإعادة التوزيع التجاري؛ حالة الترخيص ووقت التأخير يجب تأكيدهما من عقد كل مزود قبل إتاحة البيانات للمشتركين.")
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
        if check_permission(user_tier, "full_export"):
            st.download_button("تنزيل سجل الأسعار الكامل CSV", frame.to_csv(index=False).encode("utf-8-sig"),
                               file_name="tradin_finance_full_price_tape.csv", mime="text/csv")
        elif check_permission(user_tier, "limited_export"):
            st.download_button("تنزيل عينة محدودة CSV", frame.head(50).to_csv(index=False).encode("utf-8-sig"),
                               file_name="tradin_finance_limited_price_sample.csv", mime="text/csv")
        else:
            st.caption("تصدير سجل الأسعار متاح للحسابات المسجلة؛ التصدير الكامل لباقة Elite.")
    else:
        st.info("لا توجد أسعار مخزنة حتى الآن.")


with subscription:
    st.markdown('<div class="section">عضوية Tradin | المالية</div>', unsafe_allow_html=True)
    st.markdown("**الأسعار السنوية المعتمدة:** Starter — 9 USD، Pro — 99 USD، Elite — 999 USD. مدة كل باقة 365 يوماً.")
    st.warning(
        "لا يؤدي إدخال TXID إلى تفعيل العضوية. يبقى الطلب PENDING_REVIEW حتى التحقق اليدوي من المعاملة "
        "ثم اعتماد العضوية إدارياً. تسجيل الدخول لا يعني امتلاك اشتراك فعال."
    )

    try:
        subscription_settings = dict(st.secrets.get("subscription", {}))
    except Exception:
        subscription_settings = {}
    supabase_url = str(subscription_settings.get("supabase_url", "")).strip()
    supabase_anon_key = str(subscription_settings.get("supabase_anon_key", "")).strip()
    raw_plans = subscription_settings.get("plans", {})
    try:
        raw_plans = dict(raw_plans)
    except Exception:
        raw_plans = {}
    if not raw_plans:
        raw_plans = {
            "starter": {"name": "Starter", "price_usd": 9, "days": 365},
            "pro": {"name": "Pro", "price_usd": 99, "days": 365},
            "elite": {"name": "Elite", "price_usd": 999, "days": 365},
        }

    plan_rows = []
    for code, item in raw_plans.items():
        try:
            item = dict(item)
            price = float(item.get("price_usd", 0))
            days = int(item.get("days", 0))
            name = str(item.get("name", code)).strip()
            if price > 0 and days > 0 and name:
                plan_rows.append({"code": str(code), "name": name, "price_usd": price, "days": days})
        except (TypeError, ValueError):
            continue
    plan_rows.sort(key=lambda p: ("starter", "pro", "elite").index(p["code"]) if p["code"] in ("starter", "pro", "elite") else 99)

    plan_cols = st.columns(3)
    for idx, title in enumerate(("Starter", "Pro", "Elite")):
        plan = next((p for p in plan_rows if p["code"] == title.lower()), None)
        with plan_cols[idx]:
            if plan:
                st.markdown(
                    f'<div class="sub-card"><div class="micro-label">TRADIN MEMBERSHIP</div>'
                    f'<h3>{plan["name"]}</h3><div class="sub-price">{plan["price_usd"]:,.2f} USD</div>'
                    f'<div class="sub-muted">مدة الاشتراك: {plan["days"]} يوماً<br>رمز الباقة: {plan["code"]}</div></div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f'<div class="sub-card"><div class="micro-label">TRADIN MEMBERSHIP</div>'
                    f'<h3>{title}</h3><div class="sub-price">غير مهيأة</div>'
                    f'<div class="sub-muted">تحقق من إعدادات الباقة في Supabase وStreamlit Secrets.</div></div>',
                    unsafe_allow_html=True,
                )

    if not supabase_url or not supabase_anon_key:
        st.error(
            "تسجيل الدخول والطلبات غير متاحين بعد: أنشئ مشروع Supabase وشغّل "
            "SUPABASE_SUBSCRIPTIONS_SETUP.sql ثم أضف Project URL والمفتاح العام إلى Streamlit Secrets."
        )
    else:
        if "tradin_access_token" not in st.session_state:
            st.session_state["tradin_access_token"] = ""
        if "tradin_auth_user" not in st.session_state:
            st.session_state["tradin_auth_user"] = None

        access_token = st.session_state.get("tradin_access_token", "")
        auth_user = None
        if access_token:
            ok_user, user_data, user_message = current_user(supabase_url, supabase_anon_key, access_token)
            if ok_user and isinstance(user_data, dict) and user_data.get("id"):
                auth_user = user_data
                st.session_state["tradin_auth_user"] = user_data
            else:
                st.session_state["tradin_access_token"] = ""
                st.session_state["tradin_auth_user"] = None
                if user_message:
                    st.info(user_message)

        if not auth_user:
            login_col, signup_col = st.columns(2)
            with login_col:
                st.markdown("#### تسجيل الدخول")
                with st.form("tradin-login-form"):
                    login_email = st.text_input("البريد الإلكتروني", key="tradin-login-email")
                    login_password = st.text_input("كلمة المرور", type="password", key="tradin-login-password")
                    login_submit = st.form_submit_button("دخول", use_container_width=True)
                if login_submit:
                    ok_login, session_data, login_message = signin(
                        supabase_url, supabase_anon_key, login_email.strip().lower(), login_password
                    )
                    if ok_login and isinstance(session_data, dict) and session_data.get("access_token"):
                        st.session_state["tradin_access_token"] = session_data["access_token"]
                        st.session_state["tradin_auth_user"] = session_data.get("user") or {}
                        st.rerun()
                    else:
                        st.error(login_message or "تعذر تسجيل الدخول.")
            with signup_col:
                st.markdown("#### إنشاء حساب")
                with st.form("tradin-signup-form"):
                    signup_email = st.text_input("البريد الإلكتروني", key="tradin-signup-email")
                    signup_password = st.text_input("كلمة المرور (8 أحرف على الأقل)", type="password", key="tradin-signup-password")
                    signup_confirm = st.text_input("تأكيد كلمة المرور", type="password", key="tradin-signup-confirm")
                    signup_submit = st.form_submit_button("إنشاء حساب", use_container_width=True)
                if signup_submit:
                    if len(signup_password) < 8:
                        st.error("كلمة المرور يجب ألا تقل عن 8 أحرف.")
                    elif signup_password != signup_confirm:
                        st.error("كلمتا المرور غير متطابقتين.")
                    elif "@" not in signup_email or "." not in signup_email.rsplit("@", 1)[-1]:
                        st.error("أدخل بريداً إلكترونياً صحيحاً.")
                    else:
                        ok_signup, signup_data, signup_message = signup(
                            supabase_url, supabase_anon_key, signup_email.strip().lower(), signup_password
                        )
                        if ok_signup:
                            if isinstance(signup_data, dict) and signup_data.get("access_token"):
                                st.session_state["tradin_access_token"] = signup_data["access_token"]
                                st.session_state["tradin_auth_user"] = signup_data.get("user") or {}
                                st.rerun()
                            else:
                                st.success("تم إنشاء الحساب. افحص بريدك لتأكيد الحساب، ثم سجّل الدخول.")
                        else:
                            st.error(signup_message or "تعذر إنشاء الحساب.")
            st.info("بعد تفعيل تأكيد البريد في Supabase، أكمل التأكيد قبل تسجيل الدخول.")
        else:
            user_id = str(auth_user["id"])
            user_email = str(auth_user.get("email", ""))
            user_col, logout_col = st.columns([4, 1])
            user_col.success(f"تم تسجيل الدخول: {user_email}")
            if logout_col.button("تسجيل الخروج", use_container_width=True):
                st.session_state["tradin_access_token"] = ""
                st.session_state["tradin_auth_user"] = None
                st.session_state["tradin_user_tier"] = "visitor"
                st.rerun()

            membership_ok, membership, membership_message = active_membership(
                supabase_url, supabase_anon_key, access_token, user_id
            )
            if not membership_ok:
                st.session_state["tradin_user_tier"] = "free"
                st.warning(membership_message)
            elif membership:
                st.session_state["tradin_user_tier"] = str(membership.get("plan_code", "free")).lower()
                st.success(
                    f"عضويتك فعالة: {membership.get('plan_code', '').upper()} — "
                    f"تنتهي في {membership.get('expires_at', '—')}."
                )
            else:
                st.session_state["tradin_user_tier"] = "free"
                st.info("حسابك على الخطة المجانية. يمكنك إرسال طلب دفع للترقية.")

            st.markdown("#### إرسال طلب اشتراك")
            wallets_by_network = {
                "Bitcoin Mainnet": DONATION_WALLETS[0],
                "Ethereum ERC-20": DONATION_WALLETS[1],
                "BNB Smart Chain BEP-20": DONATION_WALLETS[2],
                "Solana SPL": DONATION_WALLETS[3],
            }
            network_labels = {
                "Bitcoin Mainnet": "BTC · Bitcoin Mainnet",
                "Ethereum ERC-20": "USDT · Ethereum ERC-20",
                "BNB Smart Chain BEP-20": "USDT · BNB Smart Chain BEP-20",
                "Solana SPL": "USDT · Solana SPL",
            }
            reverse_labels = {value: key for key, value in network_labels.items()}
            if plan_rows:
                with st.form("tradin-subscription-payment-form", clear_on_submit=False):
                    plan_choice = st.selectbox(
                        "الباقة",
                        options=[p["code"] for p in plan_rows],
                        format_func=lambda code: next(
                            f'{p["name"]} · {p["price_usd"]:,.2f} USD / {p["days"]} يوم'
                            for p in plan_rows if p["code"] == code
                        ),
                    )
                    network_choice = st.selectbox("أصل وشبكة الدفع", list(reverse_labels.keys()))
                    amount_received = st.number_input(
                        "المبلغ المحوّل بالأصل المختار", min_value=0.0, value=0.0,
                        step=0.0001, format="%.8f"
                    )
                    transaction_hash = st.text_input("معرّف المعاملة TXID / Signature")
                    accepted_review = st.checkbox("أفهم أن الطلب يبقى قيد المراجعة ولا يتفعّل تلقائياً.")
                    submitted = st.form_submit_button("إرسال طلب الاشتراك للمراجعة", type="primary", use_container_width=True)

                if submitted:
                    chosen_plan = next(p for p in plan_rows if p["code"] == plan_choice)
                    network = reverse_labels[network_choice]
                    wallet = wallets_by_network[network]
                    tx_hash = transaction_hash.strip()
                    if amount_received <= 0:
                        st.error("أدخل المبلغ الفعلي الذي أرسلته.")
                    elif not valid_transaction_hash(network, tx_hash):
                        st.error("صيغة معرّف المعاملة لا تطابق الشبكة المختارة.")
                    elif not accepted_review:
                        st.error("يجب الموافقة على أن الدفع يحتاج إلى مراجعة يدوية.")
                    else:
                        payload = {
                            "user_id": user_id,
                            "contact_email": user_email,
                            "plan_code": chosen_plan["code"],
                            "plan_days": chosen_plan["days"],
                            "plan_price_usd": chosen_plan["price_usd"],
                            "asset": wallet["asset"],
                            "network": network,
                            "wallet_address": wallet["address"],
                            "amount_received": amount_received,
                            "transaction_hash": tx_hash,
                            "status": "PENDING_REVIEW",
                        }
                        saved, message = submit_subscription_request(
                            supabase_url, supabase_anon_key, payload, access_token=access_token
                        )
                        if saved:
                            st.success(message)
                            explorer = transaction_explorer_url(network, tx_hash)
                            if explorer:
                                st.markdown(f"[فتح المعاملة على المستكشف]({explorer})")
                            st.caption("احتفظ بمعرّف المعاملة. ستظل حالة الطلب PENDING_REVIEW حتى التحقق والاعتماد الإداري.")
                        else:
                            st.error(message)
            else:
                st.error("لا توجد باقات صالحة. راجع أسعار الباقات ومدتها في Streamlit Secrets وجدول subscription_plans.")

    st.markdown("#### عناوين استقبال الاشتراك")
    for wallet in DONATION_WALLETS:
        with st.container(border=True):
            st.markdown(f"**{wallet['title']}**")
            st.caption(wallet["network"])
            st.code(wallet["address"], language=None)
            st.caption(wallet["notice"])
            if wallet["reference_url"]:
                st.markdown(f"[{wallet['reference_label']}]({wallet['reference_url']})")
    st.caption("تُستخدم المحافظ نفسها التي زوّدتني بها. أرسل BTC عبر Bitcoin Mainnet وUSDT عبر شبكة التوكن المطابقة فقط.")
    st.caption("لا تُخزّن هذه الواجهة مفاتيح خاصة أو عبارات استرداد، ولا تعتبر صحة شكل TXID دليلاً على وصول المال.")

with about:
    st.markdown("### Tradin | المالية — Tradin Finance · v2.4")
    st.write("تحليل مالي عالمي، قرار أوضح، مخاطرة محسوبة.")
    st.write("لوحة تحليل مالي ومراقبة بيانات فقط؛ ليست نظام تداول آلياً، ولا نصيحة استثمارية، ولا وعداً بعائد.")
    st.write("تصميم وتطوير: محمد مهدي «السوري».")
    st.write("مصادر السحابة الفعلية تعتمد على إعدادات المزودين. لا تعرض اللوحة سعراً أو أداة على أنها حية إذا لم يصل سعر موثوق وحديث.")
    st.write("غياب بيانات الشموع المغلقة أو التوافق متعدد الأطر أو الأخبار أو سياق MT5 يبقي أي خطة في WAIT.")
    st.write("المخطط ثلاثي الأبعاد وصفي ويعرض العينات المرصودة فقط؛ لا يصنع أسعاراً أو تنبؤات.")
    st.markdown("#### الروابط القانونية")
    st.markdown("[الشروط والأحكام](https://7arb.vip/terms) · [الخصوصية](https://7arb.vip/privacy) · [إخلاء المسؤولية](https://7arb.vip/disclaimer)")
    st.markdown("#### ادعم التطوير")
    st.write("المساهمات التطوعية منفصلة تماماً عن الاشتراكات المدفوعة ولا تمنح عضوية أو مزايا.")
    for offset in range(0, len(DONATION_WALLETS), 2):
        columns = st.columns(2, gap="large")
        for column, wallet in zip(columns, DONATION_WALLETS[offset:offset + 2]):
            with column:
                with st.container(border=True):
                    st.markdown(f"**{wallet['title']}**")
                    st.caption(f"الأصل: {wallet['asset']} · الشبكة: {wallet['network']}")
                    st.code(wallet["address"], language=None)
                    st.caption(wallet["notice"])
                    if wallet["reference_url"]:
                        st.markdown(f"[{wallet['reference_label']}]({wallet['reference_url']})")
    st.caption("لا توجد مفاتيح خاصة أو عبارات استرداد داخل المستودع. تحقق من الشبكة والرمز قبل أي تحويل.")

st.divider()
footer_cols = st.columns(4)
footer_cols[0].markdown("**عن Tradin**")
footer_cols[0].caption("Tradin | المالية · Tradin Finance")
footer_cols[1].markdown("**المنتج**")
footer_cols[1].caption("الأسواق · التحليل · المخاطر · العضوية")
footer_cols[2].markdown("**قانوني**")
footer_cols[2].markdown("[الشروط](https://7arb.vip/terms) · [الخصوصية](https://7arb.vip/privacy) · [إخلاء المسؤولية](https://7arb.vip/disclaimer)")
footer_cols[3].markdown("**تواصل**")
footer_cols[3].markdown("[7arb.vip](https://7arb.vip) · [app.7arb.vip](https://app.7arb.vip)")
st.caption("© 2026–2027 Tradin | المالية. جميع الحقوق محفوظة. 7arb.vip")
st.caption("الإصدار v2.4 · آخر تحديث بيانات السوق ظاهر ضمن بطاقة كل أداة · أداة تحليل فقط وليست نصيحة استثمارية.")
