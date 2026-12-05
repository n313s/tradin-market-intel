from __future__ import annotations

import sqlite3
import json
import time
from pathlib import Path

import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh

from tradin_intel.config import ROOT, env_settings
from tradin_intel.trade_plan import is_trade_plan_fresh

st.set_page_config(page_title="Tradin Market Intel", page_icon="📈", layout="wide")
st.title("Tradin Market Intel — AI Signal Desk")
st.caption("محرك كمي متعدد المصادر ونماذج احتمالية معايرة — يقرأ السوق ويقترح خطة؛ لا يرسل أوامر تداول.")
st.caption("تحديث الواجهة كل 1.2 ثانية. سرعة التحديث لا تعني أن بيانات مزودي السوق تصل بهذه السرعة.")

env = env_settings()
db_path = Path(env["database_path"])
if not db_path.is_absolute():
    db_path = (ROOT / db_path).resolve()

st_autorefresh(interval=1200, key="market-refresh")

if not db_path.exists():
    st.warning("قاعدة البيانات غير موجودة. شغّل محرك البيانات أولاً: python -m tradin_intel.engine")
    st.stop()

conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=2.0)
conn.row_factory = sqlite3.Row
try:
    signals = [json.loads(r[0]) for r in conn.execute("SELECT payload FROM latest_signals ORDER BY symbol").fetchall()]
    health = [dict(r) for r in conn.execute("SELECT * FROM source_health ORDER BY source").fetchall()]
    ticks = [dict(r) for r in conn.execute("SELECT * FROM ticks ORDER BY received_ts DESC LIMIT 200").fetchall()]
finally:
    conn.close()

if not signals:
    st.info("في انتظار أول تدفقات الأسعار. تأكد من إعداد مصادر البيانات وتشغيل المحرك.")
else:
    df = pd.DataFrame(signals)
    preferred = [c for c in ["symbol", "asset_class", "signal", "directional_score", "agreement_index",
                              "conviction_index", "reference_price", "reference_source", "quote_age_ms",
                              "active_sources", "active_groups", "directional_groups", "aligned_groups",
                              "history_seconds", "return_30s_bps", "return_180s_bps",
                              "ema_gap_bps", "rsi_14", "volatility_60s_bps", "risk_note"] if c in df.columns]
    st.subheader("ملخص السوق")
    st.dataframe(df[preferred], use_container_width=True, hide_index=True)

    st.subheader("تفاصيل الرمز")
    chosen_symbol = st.selectbox("اختر الأداة", sorted(df["symbol"].tolist()))
    row = next(x for x in signals if x["symbol"] == chosen_symbol)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("الحالة", row.get("signal", "—"))
    c2.metric("الاتجاه", f"{row.get('directional_score', 0):.1f} / 100")
    c3.metric("اتفاق المصادر", f"{row.get('agreement_index', 0):.1f}%")
    c4.metric("مؤشر الاقتناع", f"{row.get('conviction_index', 0):.1f} / 100")
    st.write("**السعر المرجعي:**", row.get("reference_price"), "· **المصدر:**", row.get("reference_source"),
             "· **عمر السعر:**", row.get("quote_age_ms"), "ms")
    st.write("**تباعد الأسعار بين المصادر (فقط إذا كانت مقارنة الأسعار مفعلة):**", row.get("price_divergence_bps"), "bps")
    st.subheader("خطة التداول المقترحة")
    plan = row.get("trade_plan") or {"status": "WAIT", "action": "NO_TRADE", "reason": "لم تصل خطة من المحرك."}
    plan_is_fresh = is_trade_plan_fresh(plan, row.get("updated_ts"), now=time.time())
    if plan_is_fresh:
        pcols = st.columns(4)
        pcols[0].metric("الاتجاه", plan.get("action", "—"))
        pcols[1].metric("احتمال اتجاه النموذج*", f"{float(plan.get('probability', 0))*100:.1f}%")
        pcols[2].metric("الحد الزمني الأقصى", f"{plan.get('time_stop_seconds', plan.get('holding_seconds'))} ثانية")
        pcols[3].metric("اللوت المحسوب", plan.get("lot"))
        st.success("اجتازت الإشارة بوابات النموذج والبيانات والمخاطر. هذه خطة مرشحة فقط وتتطلب تأكيداً يدوياً وإعادة فحص السعر.")
        st.dataframe(pd.DataFrame([{
            "نوع التداول": plan.get("trade_style"), "نوع الأمر": plan.get("order_type"),
            "الدخول": plan.get("entry"), "وقف الخسارة": plan.get("stop_loss"),
            "جني الربح": plan.get("take_profit"), "المخاطرة بعملة الحساب": plan.get("risk_cash"),
            "المخاطرة %": plan.get("risk_pct"), "الهامش التقديري": plan.get("estimated_margin"),
            "العائد/المخاطرة": plan.get("reward_risk"),
        }]), use_container_width=True, hide_index=True)
        st.warning("*احتمال تصنيف الاتجاه عند الأفق الزمني، وليس احتمال ربح الصفقة. لا ترسل أمراً اعتماداً على هذه اللقطة وحدها. أعد التحقق من Bid/Ask ومستويات SL/TP قبل أي تنفيذ يدوي.")
        st.caption("الصفقة قد تنتهي قبل الحد الزمني عند بلوغ SL/TP؛ الزمن المعروض حد أقصى للنموذج وليس مدة مضمونة.")
    else:
        if plan.get("status") == "CANDIDATE":
            st.warning("الخطة السابقة انتهت صلاحيتها أو توقف تحديث المحرك. اعتبرها ملغاة ولا تستخدم سعرها أو حجمها.")
        else:
            st.info(f"لا توجد صفقة مؤهلة حالياً: {plan.get('reason', 'WAIT')}")
        diagnostics = plan.get("diagnostics") or {}
        if diagnostics:
            st.json(diagnostics)

    preds = row.get("ai_predictions") or {}
    st.subheader("نماذج الذكاء الاصطناعي المعتمدة")
    if preds:
        pred_rows = []
        for horizon, pred in preds.items():
            pred_rows.append({
                "الأفق (ثانية)": horizon,
                "SELL %": round(float(pred.get("sell_probability", 0))*100, 2),
                "HOLD %": round(float(pred.get("hold_probability", 0))*100, 2),
                "BUY %": round(float(pred.get("buy_probability", 0))*100, 2),
                "Brier خارج العينة": pred.get("holdout_brier"),
                "ECE": pred.get("holdout_ece"),
                "الدقة الاتجاهية الاختبارية": pred.get("directional_precision"),
                "الحالة": pred.get("model_status"),
            })
        st.dataframe(pd.DataFrame(pred_rows), use_container_width=True, hide_index=True)
    else:
        st.caption("لا يوجد نموذج مؤهل محمّل. يلزم تجميع بيانات MT5 ثم تشغيل train_ai.py؛ لا يتم استبدال غياب النموذج بإشارة تخمينية.")

    if row.get("sources"):
        st.subheader("تفاصيل مزودي الأسعار")
        st.dataframe(pd.DataFrame(row["sources"]), use_container_width=True, hide_index=True)

st.subheader("صحة الاتصالات")
if health:
    health_df = pd.DataFrame(health)
    st.dataframe(health_df, use_container_width=True, hide_index=True)
else:
    st.info("لم تصل حالة اتصال بعد.")

with st.expander("آخر ticks المستلمة"):
    if ticks:
        tick_df = pd.DataFrame(ticks)
        tick_df["received_utc"] = pd.to_datetime(tick_df["received_ts"], unit="s", utc=True)
        cols = [c for c in ["received_utc", "symbol", "source", "bid", "ask", "last", "price", "volume"] if c in tick_df]
        st.dataframe(tick_df[cols], use_container_width=True, hide_index=True)
    else:
        st.caption("لا توجد ticks مسجلة بعد.")

st.divider()
st.caption("تنبيه: لا تظهر خطة BUY/SELL إلا بعد نموذج معتمد خارج العينة، وتأكيد مزودي البيانات، ووجود اتصال MT5 وحساب صالح لحساب اللوت عبر order_calc_profit/order_calc_margin. الاحتمالات إحصائية وليست ضماناً. لا تنفذ الأداة أوامر تداول.")
