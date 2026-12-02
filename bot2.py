import asyncio
import logging
import os
import uuid
from dotenv import load_dotenv
import httpx
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
    WebAppInfo,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatJoinRequestHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
import uvicorn

load_dotenv()

from database import (
    add_payment_account,
    add_poster,
    check_duplicate_slip,
    compute_image_hashes,
    create_slip,
    delete_payment_account,
    delete_poster,
    get_all_packages,
    get_all_posters,
    get_package,
    get_payment_accounts,
    get_setting,
    get_slip,
    has_approved_order,
    init_db,
    set_setting,
    toggle_package_active,
    update_package_link,
    update_package_price,
    update_slip_status,
)
from webapp import app as fastapi_app

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

os.makedirs("tmp_slips", exist_ok=True)

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
BOT_USERNAME = os.getenv("BOT_USERNAME", "KenBS1_bot")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
SLIP_LOG_CHANNEL_ID = int(os.getenv("SLIP_LOG_CHANNEL_ID", "0"))
POSTER_CHANNEL_ID = int(os.getenv("POSTER_CHANNEL_ID", "0"))
POSTER_CHANNEL_LINK = os.getenv(
    "POSTER_CHANNEL_LINK", "https://t.me/KenBS1_bot"
)
WEBAPP_URL = (
    os.getenv("WEBAPP_URL") or os.getenv("RENDER_EXTERNAL_URL") or ""
).rstrip("/")
PORT = int(os.getenv("PORT", "8000"))


def has_https_webapp() -> bool:
  return WEBAPP_URL.startswith("https://")


def build_poster_button():
  if has_https_webapp():
    return InlineKeyboardButton(
        "🎬 ဝယ်ယူကြည့်ရှုနိုင်သော ဇာတ်လမ်း Poster များကြည့်ရန်",
        web_app=WebAppInfo(url=f"{WEBAPP_URL}/miniapp/posters"),
        api_kwargs={"style": "primary"},
    )
  return InlineKeyboardButton(
      "🎬 ဝယ်ယူကြည့်ရှုနိုင်သော ဇာတ်လမ်း Poster များကြည့်ရန်",
      url=POSTER_CHANNEL_LINK,
      api_kwargs={"style": "primary"},
  )


def build_slip_button(pkg_code: str = "10m"):
  if has_https_webapp():
    return InlineKeyboardButton(
        "🧾 ငွေလွှဲပြေစာ ပို့ရန် (Mini App)",
        web_app=WebAppInfo(url=f"{WEBAPP_URL}/miniapp/slip?pkg={pkg_code}"),
        api_kwargs={"style": "success"},
    )
  return InlineKeyboardButton(
      "🧾 ငွေလွှဲပြေစာ ပို့ရန်",
      callback_data=f"upload_slip_guide:{pkg_code}",
      api_kwargs={"style": "success"},
  )


# ==========================================
# 1. CUSTOMER START & MENU UI
# ==========================================
def render_start_message(customer_name: str):
  pkgs = {p["code"]: p for p in get_all_packages()}
  special_price = int(get_setting("special_movie_price", "2000"))
  accounts = get_payment_accounts()

  acc_lines = ""
  for acc in accounts:
    acc_lines += (
        f"📱 {acc['method']} – <code>{acc['account_number']}</code>"
        f" ({acc['account_name']})\n"
    )
  if not acc_lines:
    acc_lines = "📱 Admin ထံ ဆက်သွယ်မေးမြန်းပါ\n"

  text = (
      f"မင်္ဂလာပါ <b>{customer_name}</b> ခင်ဗျာ 🙏\n"
      "🎬 <b>VIP MEMBER PRICE LIST</b> 🎬\n\n"
      "📌 <b>VIP ဇာတ်ကားဈေးနှုန်းများ</b>\n"
      f"🎥 1 Movie – {pkgs['1m']['price']:,} Ks (အထူးကား"
      f" {special_price:,} Ks)\n"
      f"🎥 10 Movies – {pkgs['10m']['price']:,} Ks\n"
      f"🎥 20 Movies – {pkgs['20m']['price']:,} Ks\n"
      f"🎥 30 Movies – {pkgs['30m']['price']:,} Ks\n\n"
      "♻️ <b>သက်တမ်းတိုး / Upgrade နှုန်းထားများ</b>\n"
      f"⚡ 10 မှ 20 Movies တိုး (+10 ကား) – {pkgs['up_20']['price']:,} Ks\n"
      f"⚡ 10 မှ 30 Movies တိုး (+20 ကား) – {pkgs['up_30']['price']:,} Ks\n\n"
      "💳 <b>ငွေလွှဲရန် အကောင့်များ</b>\n"
      f"{acc_lines}\n"
      "📩 <b>ဆက်သွယ်ရန်</b>\n"
      f"https://t.me/{BOT_USERNAME} 🖇️\n\n"
      "⚠️ <b>သတိပေးချက်</b>\n"
      "1️⃣ ကျေးဇူးပြု၍ မန်ဘာဝင်လိုသူများအနေဖြင့် အပေါ်ပါ ဈေးနှုန်းများကို"
      " သေချာဖတ်ရှုပြီး Admin စစ်ဆေးပေးချိန်ကို ခေတ္တစောင့်ဆိုင်းပေးပါရန်"
      " မေတ္တာရပ်ခံအပ်ပါသည် 🙏\n"
      '2️⃣ ငွေလွှဲပြေစာ (Payment Slip) ကို <b>"🧾 ငွေလွှဲပြေစာ ပို့ရန်"</b>'
      " နေရာတွင်သာ ပေးပို့ပေးရန် အရေးကြီးပါသည်။"
  )

  def pkg_btn(code: str, label: str, style: str = "primary"):
    p = pkgs[code]
    if p["is_active"] == 0:
      return InlineKeyboardButton(
          f"🔒 {label} (ယာယီပိတ်ထားသည်)",
          callback_data=f"pkg_closed:{code}",
          api_kwargs={"style": "danger"},
      )
    return InlineKeyboardButton(
        f"{label} – {p['price']:,} Ks",
        callback_data=f"select_pkg:{code}",
        api_kwargs={"style": style},
    )

  keyboard = [
      [pkg_btn("1m", "🎥 1 Movie", "primary")],
      [pkg_btn("10m", "🎥 10 Movies", "primary")],
      [pkg_btn("20m", "🎥 20 Movies", "primary")],
      [pkg_btn("30m", "🎥 30 Movies", "primary")],
      [
          InlineKeyboardButton(
              "♻️ သက်တမ်းတိုး / Upgrade (10->20 / 10->30)",
              callback_data="upgrade_menu",
              api_kwargs={"style": "success"},
          )
      ],
      [build_slip_button("10m")],
      [build_poster_button()],
  ]
  return text, InlineKeyboardMarkup(keyboard)


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
  user = update.effective_user
  context.user_data.clear()

  if get_setting("bot_active", "1") == "0" and user.id != ADMIN_ID:
    maint_text = (
        f"မင်္ဂလာပါ <b>{user.full_name}</b> ခင်ဗျာ 🙏\n\n"
        "⚠️ <b>ယာယီအဆင်မပြေမှုများနှင့် Server ကျနေတာကြောင့် Bot ကို"
        " ခေတ္တပိတ်ထားပါသည်။ မကြာမီ ပြန်လည်ဖွင့်လှစ်ပေးပါမည် 🙏</b>\n\n"
        "🎬 Bot ပိတ်ထားစဉ်အတွင်း ဝယ်ယူကြည့်ရှုနိုင်သော ဇာတ်လမ်း Poster"
        " များကို အောက်ပါခလုတ်မှ ဝင်ရောက်ကြည့်ရှုနိုင်ပါသည် 👇"
    )
    kb = InlineKeyboardMarkup([[build_poster_button()]])
    await update.message.reply_text(
        maint_text, parse_mode="HTML", reply_markup=kb
    )
    return

  text, reply_markup = render_start_message(user.full_name)
  await update.message.reply_text(
      text,
      parse_mode="HTML",
      reply_markup=reply_markup,
      disable_web_page_preview=True,
  )


# ==========================================
# 2. CUSTOMER PACKAGE & UPGRADE SELECTION
# ==========================================
async def customer_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
  query = update.callback_query
  data = query.data
  user = query.from_user

  if get_setting("bot_active", "1") == "0" and user.id != ADMIN_ID:
    await query.answer(
        "⚠️ Bot ကို Server ပြုပြင်ရန် ခေတ္တပိတ်ထားပါသည်။", show_alert=True
    )
    return

  await query.answer()

  if data == "back_start":
    text, reply_markup = render_start_message(user.full_name)
    await query.edit_message_text(
        text,
        parse_mode="HTML",
        reply_markup=reply_markup,
        disable_web_page_preview=True,
    )

  elif data.startswith("pkg_closed:"):
    await query.answer(
        "🔒 ဤ Package ကို ယာယီပိတ်ထားပါသည်။ အခြား Package"
        " များကို ရွေးချယ်နိုင်ပါသည်။",
        show_alert=True,
    )

  elif data == "upgrade_menu":
    pkgs = {p["code"]: p for p in get_all_packages()}
    kb = [
        [
            InlineKeyboardButton(
                f"⚡ 10 မှ 20 Movies တိုး (+10 ကား) – {pkgs['up_20']['price']:,} Ks",
                callback_data="select_pkg:up_20",
                api_kwargs={"style": "success"},
            )
        ],
        [
            InlineKeyboardButton(
                f"⚡ 10 မှ 30 Movies တိုး (+20 ကား) – {pkgs['up_30']['price']:,} Ks",
                callback_data="select_pkg:up_30",
                api_kwargs={"style": "success"},
            )
        ],
        [
            InlineKeyboardButton(
                "🔙 နောက်သို့ပြန်သွားရန်",
                callback_data="back_start",
                api_kwargs={"style": "primary"},
            )
        ],
    ]
    await query.edit_message_text(
        "♻️ <b>သက်တမ်းတိုး / Upgrade နှုန်းထားများ</b>\n\n"
        "မိမိတိုးမြှင့်လိုသော အမျိုးအစားကို အောက်တွင် ရွေးချယ်ပါ 👇",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(kb),
    )

  elif data.startswith("select_pkg:"):
    code = data.split(":")[1]
    pkg = get_package(code)
    if not pkg or pkg["is_active"] == 0:
      await query.answer("🔒 ဤ Package ကို ယာယီပိတ်ထားပါသည်။", show_alert=True)
      return

    accounts = get_payment_accounts()
    acc_lines = "\n".join([
        f"📱 {a['method']} – <code>{a['account_number']}</code> ({a['account_name']})"
        for a in accounts
    ])
    extra_note = ""
    if code == "1m":
      sp = int(get_setting("special_movie_price", "2000"))
      extra_note = f"\n✨ <i>(အထူးဇာတ်ကား ဖြစ်ပါက {sp:,} Ks လွှဲပေးပါရန်)</i>"

    msg = (
        f"🎬 <b>ရွေးချယ်ထားသော Package:</b> {pkg['name']}\n"
        f"💰 <b>ကျသင့်ငွေ:</b> {pkg['price']:,} Ks{extra_note}\n\n"
        f"💳 <b>ငွေလွှဲရန် အကောင့်များ:</b>\n{acc_lines}\n\n"
        "📌 ငွေလွှဲပြီးပါက အောက်ပါ <b>「🧾 ငွေလွှဲပြေစာ ပို့ရန်」</b> ခလုတ်ကို နှိပ်၍"
        " ပြေစာပုံ ပေးပို့ပေးပါ 👇"
    )
    kb = [
        [build_slip_button(code)],
        [
            InlineKeyboardButton(
                "🔙 မူလစာမျက်နှာသို့",
                callback_data="back_start",
                api_kwargs={"style": "primary"},
            )
        ],
    ]
    await query.edit_message_text(
        msg, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(kb)
    )

  elif data.startswith("upload_slip_guide:"):
    code = data.split(":")[1]
    context.user_data["awaiting_slip_pkg"] = code
    pkg = get_package(code)
    await query.message.reply_text(
        f"📸 <b>{pkg['name']}</b> အတွက် ငွေလွှဲပြေစာ (Screenshot) ပုံကို"
        " ယခု Chat ထဲသို့ တိုက်ရိုက် ပေးပို့လိုက်ပါ 👇",
        parse_mode="HTML",
    )


# ==========================================
# 3. ADMIN PANEL (/admin)
# ==========================================
def render_admin_dashboard():
  bot_on = get_setting("bot_active", "1") == "1"
  bot_status_label = (
      "🟢 Bot Status: ON (ဖွင့်ထား)" if bot_on else "🔴 Bot Status: OFF (ပိတ်ထား)"
  )
  bot_btn_style = "success" if bot_on else "danger"

  kb = [
      [
          InlineKeyboardButton(
              bot_status_label,
              callback_data="adm:toggle_bot",
              api_kwargs={"style": bot_btn_style},
          )
      ],
      [
          InlineKeyboardButton(
              "💰 Member ဈေးနှုန်းပြင်ရန်",
              callback_data="adm:prices_member",
              api_kwargs={"style": "primary"},
          ),
          InlineKeyboardButton(
              "♻️ သက်တမ်းတိုးဈေးပြင်ရန်",
              callback_data="adm:prices_upgrade",
              api_kwargs={"style": "primary"},
          ),
      ],
      [
          InlineKeyboardButton(
              "🔗 VIP Link များပြင်ရန်",
              callback_data="adm:links",
              api_kwargs={"style": "primary"},
          ),
          InlineKeyboardButton(
              "🔘 Package အပိတ်/အဖွင့်",
              callback_data="adm:pkg_toggles",
              api_kwargs={"style": "primary"},
          ),
      ],
      [
          InlineKeyboardButton(
              "💳 Pay အကောင့် ထည့်/ဖျက်",
              callback_data="adm:payments",
              api_kwargs={"style": "success"},
          ),
          InlineKeyboardButton(
              "🎬 Poster ထည့်/ဖျက်",
              callback_data="adm:posters",
              api_kwargs={"style": "success"},
          ),
      ],
  ]
  text = (
      "🛠 <b>@KenBS1_bot Admin Control Panel</b>\n\n"
      "စနစ်တစ်ခုလုံးကို အောက်ပါ ခလုတ်များမှ စိတ်ကြိုက် ပြင်ဆင်ထိန်းချုပ်နိုင်ပါသည် 👇"
  )
  return text, InlineKeyboardMarkup(kb)


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
  if update.effective_user.id != ADMIN_ID:
    return
  context.user_data.clear()
  text, kb = render_admin_dashboard()
  await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)


async def admin_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
  query = update.callback_query
  if query.from_user.id != ADMIN_ID:
    await query.answer("Admin Only!", show_alert=True)
    return
  await query.answer()
  data = query.data

  if data == "adm:home":
    context.user_data.clear()
    text, kb = render_admin_dashboard()
    await query.edit_message_text(text, parse_mode="HTML", reply_markup=kb)

  elif data == "adm:toggle_bot":
    curr = get_setting("bot_active", "1")
    new_val = "0" if curr == "1" else "1"
    set_setting("bot_active", new_val)
    text, kb = render_admin_dashboard()
    await query.edit_message_text(text, parse_mode="HTML", reply_markup=kb)

  elif data == "adm:prices_member":
    pkgs = {p["code"]: p for p in get_all_packages()}
    sp = int(get_setting("special_movie_price", "2000"))
    kb = [
        [
            InlineKeyboardButton(
                f"🎥 1 Movie ({pkgs['1m']['price']:,} Ks)",
                callback_data="adm:edit_price:1m",
                api_kwargs={"style": "primary"},
            ),
            InlineKeyboardButton(
                f"✨ အထူးကား ({sp:,} Ks)",
                callback_data="adm:edit_price:special",
                api_kwargs={"style": "primary"},
            ),
        ],
        [
            InlineKeyboardButton(
                f"🎥 10 Movies ({pkgs['10m']['price']:,} Ks)",
                callback_data="adm:edit_price:10m",
                api_kwargs={"style": "primary"},
            )
        ],
        [
            InlineKeyboardButton(
                f"🎥 20 Movies ({pkgs['20m']['price']:,} Ks)",
                callback_data="adm:edit_price:20m",
                api_kwargs={"style": "primary"},
            )
        ],
        [
            InlineKeyboardButton(
                f"🎥 30 Movies ({pkgs['30m']['price']:,} Ks)",
                callback_data="adm:edit_price:30m",
                api_kwargs={"style": "primary"},
            )
        ],
        [InlineKeyboardButton("🔙 Admin Home", callback_data="adm:home")],
    ]
    await query.edit_message_text(
        "💰 <b>Member ဈေးနှုန်း ပြင်ဆင်ရန်</b>\nပြင်လိုသော Package ကို နှိပ်ပါ 👇",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(kb),
    )

  elif data == "adm:prices_upgrade":
    pkgs = {p["code"]: p for p in get_all_packages()}
    kb = [
        [
            InlineKeyboardButton(
                f"⚡ 10 -> 20 Movies ({pkgs['up_20']['price']:,} Ks)",
                callback_data="adm:edit_price:up_20",
                api_kwargs={"style": "success"},
            )
        ],
        [
            InlineKeyboardButton(
                f"⚡ 10 -> 30 Movies ({pkgs['up_30']['price']:,} Ks)",
                callback_data="adm:edit_price:up_30",
                api_kwargs={"style": "success"},
            )
        ],
        [InlineKeyboardButton("🔙 Admin Home", callback_data="adm:home")],
    ]
    await query.edit_message_text(
        "♻️ <b>သက်တမ်းတိုး / Upgrade ဈေးနှုန်း ပြင်ဆင်ရန်</b>\nပြင်လိုသော"
        " နှုန်းထားကို နှိပ်ပါ 👇",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(kb),
    )

  elif data.startswith("adm:edit_price:"):
    target = data.split(":")[2]
    context.user_data["admin_state"] = f"set_price:{target}"
    await query.message.reply_text(
        f"✍️ <b>{target}</b> အတွက် ဈေးနှုန်းအသစ် (ဂဏန်းသီးသန့် ဥပမာ- 5000) ကို"
        " ရိုက်ထည့်ပေးပါ:",
        parse_mode="HTML",
    )

  elif data == "adm:links":
    pkgs = get_all_packages()
    lines = ["🔗 <b>လက်ရှိ VIP Link များ</b>\n"]
    kb = []
    for p in pkgs:
      lines.append(f"• <b>{p['name']}</b>: <code>{p['invite_link']}</code>")
      kb.append([
          InlineKeyboardButton(
              f"✏️ {p['name']} Link ပြင်ရန်",
              callback_data=f"adm:edit_link:{p['code']}",
              api_kwargs={"style": "primary"},
          )
      ])
    kb.append([InlineKeyboardButton("🔙 Admin Home", callback_data="adm:home")])
    await query.edit_message_text(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(kb),
        disable_web_page_preview=True,
    )

  elif data.startswith("adm:edit_link:"):
    code = data.split(":")[2]
    context.user_data["admin_state"] = f"set_link:{code}"
    await query.message.reply_text(
        f"🔗 <b>{code}</b> အတွက် Telegram Invite Link အသစ်ကို ပေးပို့ပါ:\n"
        "<i>(မှတ်ချက်: Join Request ဖမ်းယူနိုင်ရန် Channel/Group တွင် Approve New"
        " Members ဖွင့်ထားသော Link ဖြစ်ရပါမည်)</i>",
        parse_mode="HTML",
    )

  elif data == "adm:pkg_toggles":
    pkgs = get_all_packages()
    kb = []
    for p in pkgs:
      st = "🟢 ON" if p["is_active"] == 1 else "🔴 OFF"
      style = "success" if p["is_active"] == 1 else "danger"
      kb.append([
          InlineKeyboardButton(
              f"{p['name']} — [{st}]",
              callback_data=f"adm:toggle_pkg:{p['code']}",
              api_kwargs={"style": style},
          )
      ])
    kb.append([InlineKeyboardButton("🔙 Admin Home", callback_data="adm:home")])
    await query.edit_message_text(
        "🔘 <b>Package တစ်ခုချင်းစီ အပိတ်/အဖွင့် ပြုလုပ်ရန်</b>\n"
        "ခလုတ်ကို နှိပ်၍ အပိတ်/အဖွင့် ပြောင်းလဲနိုင်ပါသည် 👇",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(kb),
    )

  elif data.startswith("adm:toggle_pkg:"):
    code = data.split(":")[2]
    toggle_package_active(code)
    pkgs = get_all_packages()
    kb = []
    for p in pkgs:
      st = "🟢 ON" if p["is_active"] == 1 else "🔴 OFF"
      style = "success" if p["is_active"] == 1 else "danger"
      kb.append([
          InlineKeyboardButton(
              f"{p['name']} — [{st}]",
              callback_data=f"adm:toggle_pkg:{p['code']}",
              api_kwargs={"style": style},
          )
      ])
    kb.append([InlineKeyboardButton("🔙 Admin Home", callback_data="adm:home")])
    await query.edit_message_reply_markup(reply_markup=InlineKeyboardMarkup(kb))

  elif data == "adm:payments":
    accounts = get_payment_accounts()
    lines = ["💳 <b>လက်ရှိ ငွေလွှဲအကောင့်များ</b>\n"]
    kb = []
    for a in accounts:
      lines.append(
          f"• {a['method']} – <code>{a['account_number']}</code>"
          f" ({a['account_name']})"
      )
      kb.append([
          InlineKeyboardButton(
              f"🗑 ဖျက်မည်: {a['method']} ({a['account_number']})",
              callback_data=f"adm:del_pay:{a['id']}",
              api_kwargs={"style": "danger"},
          )
      ])
    kb.append([
        InlineKeyboardButton(
            "➕ Pay အကောင့်အသစ် ထည့်ရန်",
            callback_data="adm:add_pay",
            api_kwargs={"style": "success"},
        )
    ])
    kb.append([InlineKeyboardButton("🔙 Admin Home", callback_data="adm:home")])
    await query.edit_message_text(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(kb),
    )

  elif data == "adm:add_pay":
    context.user_data["admin_state"] = "add_pay"
    await query.message.reply_text(
        "➕ <b>ငွေလွှဲအကောင့်အသစ် ထည့်ရန်</b>\n"
        "အောက်ပါပုံစံအတိုင်း <code>|</code> ခြား၍ ရိုက်ပို့ပါ:\n"
        "<code>WavePay | 09799999999 | U Aung Aung</code>",
        parse_mode="HTML",
    )

  elif data.startswith("adm:del_pay:"):
    acc_id = int(data.split(":")[2])
    delete_payment_account(acc_id)
    accounts = get_payment_accounts()
    lines = ["💳 <b>လက်ရှိ ငွေလွှဲအကောင့်များ</b>\n"]
    kb = []
    for a in accounts:
      lines.append(
          f"• {a['method']} – <code>{a['account_number']}</code>"
          f" ({a['account_name']})"
      )
      kb.append([
          InlineKeyboardButton(
              f"🗑 ဖျက်မည်: {a['method']} ({a['account_number']})",
              callback_data=f"adm:del_pay:{a['id']}",
              api_kwargs={"style": "danger"},
          )
      ])
    kb.append([
        InlineKeyboardButton(
            "➕ Pay အကောင့်အသစ် ထည့်ရန်",
            callback_data="adm:add_pay",
            api_kwargs={"style": "success"},
        )
    ])
    kb.append([InlineKeyboardButton("🔙 Admin Home", callback_data="adm:home")])
    await query.edit_message_text(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(kb),
    )

  elif data == "adm:posters":
    posters = get_all_posters()
    kb = [[
        InlineKeyboardButton(
            "➕ Poster အသစ် ထည့်ရန်",
            callback_data="adm:add_poster",
            api_kwargs={"style": "success"},
        )
    ]]
    for p in posters[:15]:
      kb.append([
          InlineKeyboardButton(
              f"🗑 ဖျက်မည်: #{p['id']} {p['title'][:22]}",
              callback_data=f"adm:del_poster:{p['id']}",
              api_kwargs={"style": "danger"},
          )
      ])
    kb.append([InlineKeyboardButton("🔙 Admin Home", callback_data="adm:home")])
    await query.edit_message_text(
        f"🎬 <b>ဇာတ်လမ်း Poster စီမံခန့်ခွဲမှု (စုစုပေါင်း: {len(posters)} ခု)</b>\n"
        "<i>(Poster Channel ထဲသို့ ပုံတင်လိုက်လျှင်လည်း Bot က file_id ဖြင့်"
        " အလိုအလျောက် ပေါင်းထည့်ပေးပါမည်)</i>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(kb),
    )

  elif data == "adm:add_poster":
    context.user_data["admin_state"] = "add_poster"
    await query.message.reply_text(
        "🖼 <b>Poster အသစ် ထည့်ရန်</b>\n"
        "ဇာတ်လမ်း Poster ပုံကို <b>Caption (ဇာတ်ကားနာမည်)</b> နှင့်တကွ"
        " ပေးပို့လိုက်ပါ 👇",
        parse_mode="HTML",
    )

  elif data.startswith("adm:del_poster:"):
    pid = int(data.split(":")[2])
    delete_poster(pid)
    posters = get_all_posters()
    kb = [[
        InlineKeyboardButton(
            "➕ Poster အသစ် ထည့်ရန်",
            callback_data="adm:add_poster",
            api_kwargs={"style": "success"},
        )
    ]]
    for p in posters[:15]:
      kb.append([
          InlineKeyboardButton(
              f"🗑 ဖျက်မည်: #{p['id']} {p['title'][:22]}",
              callback_data=f"adm:del_poster:{p['id']}",
              api_kwargs={"style": "danger"},
          )
      ])
    kb.append([InlineKeyboardButton("🔙 Admin Home", callback_data="adm:home")])
    await query.edit_message_text(
        f"🎬 <b>ဇာတ်လမ်း Poster စီမံခန့်ခွဲမှု (စုစုပေါင်း: {len(posters)} ခု)</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(kb),
    )

  elif data.startswith("adm:reply_to:"):
    target_uid = int(data.split(":")[2])
    context.user_data["admin_state"] = f"reply_user:{target_uid}"
    await query.message.reply_text(
        f"💬 User ID <code>{target_uid}</code> ထံ ပြန်ပို့လိုသော စာသား (သို့မဟုတ်)"
        " ပုံကို ပေးပို့ပါ:",
        parse_mode="HTML",
    )


# ==========================================
# 4. SLIP ACCEPT / REJECT & AUDIT LOG CHANNEL (Uses tg_file_id)
# ==========================================
async def slip_decision_callbacks(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
  query = update.callback_query
  if query.from_user.id != ADMIN_ID:
    await query.answer("Admin Only!", show_alert=True)
    return
  await query.answer()

  action, slip_id_str = query.data.split(":")
  slip_id = int(slip_id_str)
  slip = get_slip(slip_id)
  if not slip:
    await query.message.reply_text("❌ Slip မှတ်တမ်း မတွေ့ပါ။")
    return

  if slip["status"] != "pending":
    await query.answer(
        f"ဤပြေစာကို {slip['status'].upper()} လုပ်ပြီးသားဖြစ်ပါသည်။",
        show_alert=True,
    )
    return

  pkg = get_package(slip["package_code"])

  if action == "slip_accept":
    update_slip_status(slip_id, "approved")
    invite_link = pkg["invite_link"] if pkg else "Admin ထံ ဆက်သွယ်ပါ"

    if slip["user_id"] > 0:
      link_kb = InlineKeyboardMarkup([[
          InlineKeyboardButton(
              "🎬 VIP Channel သို့ ဝင်ရောက်ရန်",
              url=invite_link,
              api_kwargs={"style": "success"},
          )
      ]])
      await context.bot.send_message(
          chat_id=slip["user_id"],
          text=(
              f"🎉 <b>ဂုဏ်ယူပါတယ်! လူကြီးမင်း၏ ငွေလွှဲပြေစာ (#{slip_id}) ကို"
              " Admin မှ အတည်ပြုလိုက်ပါပြီ။</b>\n\n"
              f"🎬 <b>Package:</b> {slip['package_name']}\n"
              f"🔗 <b>VIP Link:</b> {invite_link}\n\n"
              "📌 <i>Link ကို နှိပ်ပြီး Request to Join လုပ်ပေးပါ။ Admin မှ"
              " ချက်ချင်း လက်ခံပေးပါမည် 🙏</i>"
          ),
          parse_mode="HTML",
          reply_markup=link_kb,
      )

    # Telegram file_id ဖြင့် စာရင်းစစ် Channel သို့ တိုက်ရိုက်ပို့မည် (Restart ကျလည်း အမြဲအလုပ်လုပ်မည်)
    tg_file_id = slip.get("tg_file_id") or (
        query.message.photo[-1].file_id if query.message.photo else ""
    )
    if SLIP_LOG_CHANNEL_ID != 0 and tg_file_id:
      uname = f"@{slip['username']}" if slip["username"] else "မရှိပါ"
      audit_caption = (
          f"✅ <b>APPROVED PAYMENT SLIP (#{slip_id})</b>\n"
          f"👤 <b>Customer:</b> {slip['user_name']} ({uname})\n"
          f"🆔 <b>User ID:</b> <code>{slip['user_id']}</code>\n"
          f"🎬 <b>Package:</b> {slip['package_name']}\n"
          f"💰 <b>Amount:</b> {slip['amount']:,} Ks\n"
          f"🕒 <b>Time:</b> {slip['created_at']}"
      )
      await context.bot.send_photo(
          chat_id=SLIP_LOG_CHANNEL_ID,
          photo=tg_file_id,
          caption=audit_caption,
          parse_mode="HTML",
      )

    await query.edit_message_caption(
        caption=(
            (query.message.caption or "")
            + "\n\n✅ <b>[ACCEPTED — VIP Link ပို့ပြီး & စာရင်းစစ် Channel"
            " သိမ်းဆည်းပြီး]</b>"
        ),
        parse_mode="HTML",
    )

  elif action == "slip_reject":
    update_slip_status(slip_id, "rejected")
    if slip["user_id"] > 0:
      await context.bot.send_message(
          chat_id=slip["user_id"],
          text=(
              f"❌ <b>လူကြီးမင်း၏ ငွေလွှဲပြေစာ (#{slip_id}) ကို Admin မှ"
              " ငြင်းပယ်လိုက်ပါသည်။</b>\n"
              "ငွေလွှဲပြေစာ မမှန်ကန်ခြင်း (သို့မဟုတ်) ငွေမဝင်သေးခြင်း ဖြစ်နိုင်ပါသည်။"
              " အသေးစိတ်သိရှိလိုပါက ဤနေရာတွင် စာပို့မေးမြန်းနိုင်ပါသည် 🙏"
          ),
          parse_mode="HTML",
      )
    await query.edit_message_caption(
        caption=(
            (query.message.caption or "")
            + "\n\n❌ <b>[REJECTED — Customer ထံ အကြောင်းကြားပြီး]</b>"
        ),
        parse_mode="HTML",
    )


# ==========================================
# 5. VIP LINK JOIN REQUEST APPROVAL
# ==========================================
async def handle_join_request(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
  req = update.chat_join_request
  user = req.from_user
  chat = req.chat

  verified = has_approved_order(user.id)
  status_badge = (
      "✅ ငွေလွှဲအတည်ပြုပြီးသား Member ဖြစ်ပါသည်"
      if verified
      else "⚠️ ငွေလွှဲမှတ်တမ်း မတွေ့ရသေးပါ"
  )

  text = (
      "🚪 <b>VIP Channel ဝင်ခွင့်တောင်းခံမှု (Join Request)</b>\n\n"
      f"📺 <b>Channel:</b> {chat.title}\n"
      f"👤 <b>User:</b> {user.full_name} (@{user.username or 'မရှိပါ'})\n"
      f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
      f"📋 <b>စနစ်စစ်ဆေးချက်:</b> {status_badge}\n\n"
      "လက်ခံမည်လား ရွေးချယ်ပေးပါ 👇"
  )
  kb = InlineKeyboardMarkup([[
      InlineKeyboardButton(
          "✅ လက်ခံမည် (Approve)",
          callback_data=f"join_ok:{chat.id}:{user.id}",
          api_kwargs={"style": "success"},
      ),
      InlineKeyboardButton(
          "❌ ငြင်းပယ်မည် (Decline)",
          callback_data=f"join_no:{chat.id}:{user.id}",
          api_kwargs={"style": "danger"},
      ),
  ]])
  await context.bot.send_message(
      chat_id=ADMIN_ID, text=text, parse_mode="HTML", reply_markup=kb
  )


async def join_decision_callbacks(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
  query = update.callback_query
  if query.from_user.id != ADMIN_ID:
    return
  await query.answer()

  action, chat_id_s, user_id_s = query.data.split(":")
  chat_id, user_id = int(chat_id_s), int(user_id_s)

  try:
    if action == "join_ok":
      await context.bot.approve_chat_join_request(
          chat_id=chat_id, user_id=user_id
      )
      await query.edit_message_text(
          query.message.text + "\n\n✅ <b>[ဝင်ခွင့် လက်ခံလိုက်ပါပြီ]</b>",
          parse_mode="HTML",
      )
      await context.bot.send_message(
          chat_id=user_id,
          text="✅ VIP Channel သို့ ဝင်ခွင့်ပြုလိုက်ပါပြီ ခင်ဗျာ 🎬🍿",
      )
    else:
      await context.bot.decline_chat_join_request(
          chat_id=chat_id, user_id=user_id
      )
      await query.edit_message_text(
          query.message.text + "\n\n❌ <b>[ဝင်ခွင့် ငြင်းပယ်လိုက်ပါပြီ]</b>",
          parse_mode="HTML",
      )
  except Exception as e:
    await query.message.reply_text(f"⚠️ Join Request လုပ်ဆောင်ရာတွင် Error: {e}")


# ==========================================
# 6. AUTO-ADD POSTERS FROM POSTER CHANNEL (file_id သီးသန့် သိမ်းမည်)
# ==========================================
async def handle_channel_poster(
    update: Update, context: ContextTypes.DEFAULT_TYPE
):
  post = update.channel_post
  if not post or post.chat.id != POSTER_CHANNEL_ID or not post.photo:
    return

  file_id = post.photo[-1].file_id
  title = (post.caption or "VIP Movie").split("\n")[0][:80]
  pid = add_poster(title=title, file_id=file_id)

  if ADMIN_ID != 0:
    await context.bot.send_message(
        chat_id=ADMIN_ID,
        text=(
            f"🎬 <b>Poster Channel မှ ဇာတ်လမ်း Poster အသစ် (#{pid}) ကို"
            f" အလိုအလျောက် ထည့်သွင်းပြီးပါပြီ!</b>\n📌 Title: {title}"
        ),
        parse_mode="HTML",
    )


# ==========================================
# 7. MESSAGE HANDLER (ADMIN INPUTS & CUSTOMER SUPPORT / REPLY)
# ==========================================
async def handle_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
  msg = update.message
  if not msg:
    return
  user = msg.from_user

  # --- A. ADMIN INPUTS ---
  if user.id == ADMIN_ID:
    state = context.user_data.get("admin_state", "")

    if state.startswith("set_price:"):
      target = state.split(":")[1]
      try:
        new_price = int(msg.text.strip().replace(",", ""))
        if target == "special":
          set_setting("special_movie_price", str(new_price))
        else:
          update_package_price(target, new_price)
        context.user_data.clear()
        await msg.reply_text(
            f"✅ <b>{target}</b> ဈေးနှုန်းကို <b>{new_price:,} Ks</b> သို့"
            " ပြောင်းလဲပြီးပါပြီ!",
            parse_mode="HTML",
        )
      except ValueError:
        await msg.reply_text("❌ ဂဏန်းသီးသန့်သာ ရိုက်ထည့်ပေးပါ (ဥပမာ- 5000)။")
      return

    elif state.startswith("set_link:"):
      code = state.split(":")[1]
      new_link = msg.text.strip()
      update_package_link(code, new_link)
      context.user_data.clear()
      await msg.reply_text(
          f"✅ <b>{code}</b> အတွက် VIP Link အသစ်ကို သိမ်းဆည်းပြီးပါပြီ!",
          parse_mode="HTML",
      )
      return

    elif state == "add_pay":
      parts = [p.strip() for p in (msg.text or "").split("|")]
      if len(parts) != 3:
        await msg.reply_text(
            "❌ ပုံစံမှားနေပါသည်။ <code>WavePay | 09799999999 | Name</code>"
            " အတိုင်း ပို့ပေးပါ။",
            parse_mode="HTML",
        )
        return
      add_payment_account(parts[0], parts[1], parts[2])
      context.user_data.clear()
      await msg.reply_text(
          f"✅ <b>{parts[0]} ({parts[1]})</b> ကို ထည့်သွင်းပြီးပါပြီ!",
          parse_mode="HTML",
      )
      return

    elif state == "add_poster":
      if not msg.photo:
        await msg.reply_text("❌ ကျေးဇူးပြု၍ Poster ပုံနှင့်တကွ ပေးပို့ပါ။")
        return
      file_id = msg.photo[-1].file_id
      title = (msg.caption or "VIP Movie").strip()[:80]
      pid = add_poster(title=title, file_id=file_id)
      context.user_data.clear()
      await msg.reply_text(
          f"✅ Poster အသစ် (#{pid} - {title}) ကို ထည့်သွင်းပြီးပါပြီ!",
          parse_mode="HTML",
      )
      return

    elif state.startswith("reply_user:"):
      target_uid = int(state.split(":")[1])
      try:
        if msg.photo:
          await context.bot.send_photo(
              chat_id=target_uid,
              photo=msg.photo[-1].file_id,
              caption=f"📩 <b>Admin မှ ပြန်ကြားစာ:</b>\n{msg.caption or ''}",
              parse_mode="HTML",
          )
        else:
          await context.bot.send_message(
              chat_id=target_uid,
              text=f"📩 <b>Admin မှ ပြန်ကြားစာ:</b>\n\n{msg.text}",
              parse_mode="HTML",
          )
        context.user_data.clear()
        await msg.reply_text("✅ Customer ထံ စာပြန်ပို့ပြီးပါပြီ!")
      except Exception as e:
        await msg.reply_text(f"❌ စာပို့မရပါ: {e}")
      return

  # --- B. CUSTOMER MESSAGES & DIRECT SLIP FALLBACK ---
  if get_setting("bot_active", "1") == "0" and user.id != ADMIN_ID:
    kb = InlineKeyboardMarkup([[build_poster_button()]])
    await msg.reply_text(
        "⚠️ <b>ယာယီအဆင်မပြေမှုများနှင့် Server ကျနေတာကြောင့် Bot ကို"
        " ခေတ္တပိတ်ထားပါသည်။ မကြာမီ ပြန်လည်ဖွင့်လှစ်ပေးပါမည် 🙏</b>",
        parse_mode="HTML",
        reply_markup=kb,
    )
    return

  if msg.photo and "awaiting_slip_pkg" in context.user_data:
    pkg_code = context.user_data.pop("awaiting_slip_pkg")
    pkg = get_package(pkg_code)
    tg_file_id = msg.photo[-1].file_id
    tg_file = await msg.photo[-1].get_file()
    temp_path = os.path.join("tmp_slips", f"{uuid.uuid4().hex}.jpg")

    try:
      await tg_file.download_to_drive(temp_path)
      sha256_hash, dhash = compute_image_hashes(temp_path)
    finally:
      if os.path.exists(temp_path):
        os.remove(temp_path)

    duplicate = check_duplicate_slip(sha256_hash, dhash)
    slip_id = create_slip(
        user_id=user.id,
        user_name=user.full_name,
        username=user.username or "",
        package_code=pkg["code"],
        package_name=pkg["name"],
        amount=pkg["price"],
        sha256_hash=sha256_hash,
        dhash=dhash,
        tg_file_id=tg_file_id,
    )
    warning_block = ""
    if duplicate:
      warning_block = (
          "\n🚨🚨 <b>သတိပေးချက်: ဤငွေလွှဲပြေစာကို ယခင်က အသုံးပြုပြီးသား"
          " ဖြစ်နေပါသည်!</b> 🚨🚨\n"
          f"⚠️ ယခင် Order ID: <code>#{duplicate['id']}</code> | အသုံးပြုသူ:"
          f" {duplicate['user_name']}\n"
      )
    caption = (
        f"🧾 <b>ငွေလွှဲပြေစာ အသစ်ရောက်ရှိပါသည် (#{slip_id})</b>\n"
        f"{warning_block}\n"
        f"👤 <b>Customer:</b> {user.full_name} (@{user.username or 'မရှိပါ'})\n"
        f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
        f"🎬 <b>Package:</b> {pkg['name']}\n"
        f"💰 <b>ကျသင့်ငွေ:</b> {pkg['price']:,} Ks"
    )
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "✅ Accept",
            callback_data=f"slip_accept:{slip_id}",
            api_kwargs={"style": "success"},
        ),
        InlineKeyboardButton(
            "❌ Reject",
            callback_data=f"slip_reject:{slip_id}",
            api_kwargs={"style": "danger"},
        ),
    ]])
    await context.bot.send_photo(
        chat_id=ADMIN_ID,
        photo=tg_file_id,
        caption=caption,
        parse_mode="HTML",
        reply_markup=kb,
    )
    await msg.reply_text(
        f"✅ ငွေလွှဲပြေစာ (#{slip_id}) ပေးပို့ပြီးပါပြီ။ Admin စစ်ဆေးပေးပါမည် 🙏"
    )
    return

  if user.id != ADMIN_ID:
    reply_kb = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "💬 Reply ပြန်ရန်",
            callback_data=f"adm:reply_to:{user.id}",
            api_kwargs={"style": "primary"},
        )
    ]])
    info_header = (
        f"📩 <b>Customer ထံမှ စာအသစ်</b>\n"
        f"👤 {user.full_name} (@{user.username or 'မရှိပါ'}) | ID:"
        f" <code>{user.id}</code>\n"
        "──────────────────\n"
    )
    if msg.photo:
      await context.bot.send_photo(
          chat_id=ADMIN_ID,
          photo=msg.photo[-1].file_id,
          caption=info_header + (msg.caption or ""),
          parse_mode="HTML",
          reply_markup=reply_kb,
      )
    else:
      await context.bot.send_message(
          chat_id=ADMIN_ID,
          text=info_header + (msg.text or ""),
          parse_mode="HTML",
          reply_markup=reply_kb,
      )
    await msg.reply_text(
        "✅ လူကြီးမင်း၏ စာကို Admin ထံ ပေးပို့ပြီးပါပြီ။ မကြာမီ ပြန်လည်ဖြေကြားပေးပါမည် 🙏"
    )


# ==========================================
# 8. KEEP-ALIVE (မအိပ်အောင် ၁၀ မိနစ်တစ်ခါ နှိုးပေးမည့်စနစ်)
# ==========================================
async def keep_alive_loop():
  if not has_https_webapp():
    logging.info("WEBAPP_URL မရှိသေး၍ Auto-Ping ကို ခေတ္တကျော်ထားပါသည်။")
    return

  ping_url = f"{WEBAPP_URL}/ping"
  await asyncio.sleep(30)

  async with httpx.AsyncClient(timeout=15.0) as client:
    while True:
      try:
        res = await client.get(ping_url)
        logging.info(f"💓 Keep-Alive Ping -> {ping_url} [{res.status_code}]")
      except Exception as e:
        logging.warning(f"⚠️ Keep-Alive Ping Error: {e}")
      await asyncio.sleep(600)


# ==========================================
# 9. RUN BOT + FASTAPI MINI APP TOGETHER
# ==========================================
async def main():
  init_db()

  tg_app = Application.builder().token(BOT_TOKEN).build()
  tg_app.add_handler(CommandHandler("start", start_cmd))
  tg_app.add_handler(CommandHandler("admin", admin_cmd))
  tg_app.add_handler(
      CallbackQueryHandler(
          customer_callbacks,
          pattern="^(back_start|upgrade_menu|pkg_closed:|select_pkg:|upload_slip_guide:)",
      )
  )
  tg_app.add_handler(
      CallbackQueryHandler(admin_callbacks, pattern="^adm:")
  )
  tg_app.add_handler(
      CallbackQueryHandler(
          slip_decision_callbacks, pattern="^(slip_accept:|slip_reject:)"
      )
  )
  tg_app.add_handler(
      CallbackQueryHandler(
          join_decision_callbacks, pattern="^(join_ok:|join_no:)"
      )
  )
  tg_app.add_handler(ChatJoinRequestHandler(handle_join_request))
  tg_app.add_handler(
      MessageHandler(
          filters.ChatType.CHANNEL & filters.PHOTO, handle_channel_poster
      )
  )
  tg_app.add_handler(
      MessageHandler(
          filters.ChatType.PRIVATE & ~filters.COMMAND, handle_messages
      )
  )

  config = uvicorn.Config(fastapi_app, host="0.0.0.0", port=PORT, log_level="info")
  server = uvicorn.Server(config)

  async with tg_app:
    await tg_app.start()
    await tg_app.updater.start_polling(
        drop_pending_updates=True,
        allowed_updates=[
            "message",
            "callback_query",
            "chat_join_request",
            "channel_post",
        ],
    )
    ping_task = asyncio.create_task(keep_alive_loop())
    print(f"🚀 @{BOT_USERNAME} (MongoDB + file_id) running on port {PORT}...")

    try:
      await server.serve()
    finally:
      ping_task.cancel()
      await tg_app.updater.stop()
      await tg_app.stop()


if __name__ == "__main__":
  asyncio.run(main())
