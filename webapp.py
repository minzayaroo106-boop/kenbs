import os
import uuid
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import HTMLResponse
import httpx
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup

load_dotenv()

from database import (
    check_duplicate_slip,
    compute_image_hashes,
    create_slip,
    get_all_packages,
    get_all_posters,
    get_package,
    get_payment_accounts,
    get_setting,
    update_slip_file_id,
)

os.makedirs("tmp_slips", exist_ok=True)

app = FastAPI(title="KenBS1_bot Mini App")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))


# --- Keep-Alive / Health Check Endpoint ---
@app.api_route("/", methods=["GET", "HEAD"])
@app.api_route("/ping", methods=["GET", "HEAD"])
async def health_check():
  return {"status": "alive", "bot": "KenBS1_bot"}


# --- Telegram file_id Photo Proxy (Render Restart ကျလည်း ပုံမပျောက်စေရန်) ---
@app.get("/api/tg_photo/{file_id}")
async def proxy_tg_photo(file_id: str):
  async with httpx.AsyncClient(timeout=20.0) as client:
    meta_res = await client.get(
        f"https://api.telegram.org/bot{BOT_TOKEN}/getFile",
        params={"file_id": file_id},
    )
    meta = meta_res.json()
    if not meta.get("ok"):
      raise HTTPException(status_code=404, detail="Photo not found on Telegram")

    tg_file_path = meta["result"]["file_path"]
    img_res = await client.get(
        f"https://api.telegram.org/file/bot{BOT_TOKEN}/{tg_file_path}"
    )
    if img_res.status_code != 200:
      raise HTTPException(status_code=404, detail="Could not download photo")

    return Response(
        content=img_res.content,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/miniapp/slip", response_class=HTMLResponse)
async def slip_miniapp_page(pkg: str = "10m"):
  packages = get_all_packages()
  accounts = get_payment_accounts()
  special_price = get_setting("special_movie_price", "2000")

  pkg_options_html = ""
  for p in packages:
    if p["is_active"] == 1:
      selected = "selected" if p["code"] == pkg else ""
      label = f"{p['name']} — {p['price']:,} Ks"
      if p["code"] == "1m":
        label += f" (အထူးကား {int(special_price):,} Ks)"
      pkg_options_html += (
          f'<option value="{p["code"]}" {selected}>{label}</option>'
      )

  acc_html = ""
  for a in accounts:
    acc_html += f"""
        <div class="acc-box" onclick="copyText('{a['account_number']}')">
            <div>
                <div class="acc-method">📱 {a['method']} — <b>{a['account_number']}</b></div>
                <div class="acc-name">အမည်: {a['account_name']}</div>
            </div>
            <span class="copy-badge">Copy</span>
        </div>
        """

  return f"""
    <!DOCTYPE html>
    <html lang="my">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>🧾 ငွေလွှဲပြေစာ ပို့ရန်</title>
        <script src="https://telegram.org/js/telegram-web-app.js"></script>
        <style>
            body {{
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                background: var(--tg-theme-bg-color, #121212);
                color: var(--tg-theme-text-color, #ffffff);
                margin: 0; padding: 16px;
            }}
            .card {{
                background: var(--tg-theme-secondary-bg-color, #1e1e24);
                border-radius: 14px; padding: 16px; margin-bottom: 14px;
                box-shadow: 0 4px 12px rgba(0,0,0,0.2);
            }}
            h2 {{ margin: 0 0 12px 0; font-size: 18px; text-align: center; color: #38bdf8; }}
            label {{ display: block; margin-bottom: 6px; font-weight: 600; font-size: 14px; }}
            select, input[type="file"] {{
                width: 100%; padding: 12px; border-radius: 10px;
                border: 1px solid #334155; background: #0f172a; color: #fff;
                font-size: 14px; box-sizing: border-box; margin-bottom: 12px;
            }}
            .acc-box {{
                display: flex; justify-content: space-between; align-items: center;
                background: #0f172a; padding: 10px 12px; border-radius: 10px;
                margin-bottom: 8px; border-left: 4px solid #22c55e; cursor: pointer;
            }}
            .acc-method {{ font-size: 14px; }}
            .acc-name {{ font-size: 12px; color: #94a3b8; margin-top: 2px; }}
            .copy-badge {{
                background: #22c55e; color: #000; font-weight: bold;
                font-size: 11px; padding: 4px 8px; border-radius: 6px;
            }}
            #preview {{
                max-width: 100%; border-radius: 10px; margin-top: 8px; display: none;
            }}
            .btn-submit {{
                width: 100%; padding: 14px; border: none; border-radius: 12px;
                background: linear-gradient(135deg, #22c55e, #16a34a);
                color: white; font-size: 16px; font-weight: bold; cursor: pointer;
            }}
            .btn-submit:disabled {{ opacity: 0.6; cursor: not-allowed; }}
            .status-msg {{ text-align: center; margin-top: 12px; font-size: 14px; }}
        </style>
    </head>
    <body>
        <div class="card">
            <h2>💳 ငွေလွှဲရန် အကောင့်များ (နှိပ်၍ Copy ယူပါ)</h2>
            {acc_html}
        </div>

        <div class="card">
            <h2>🧾 ငွေလွှဲပြေစာ (Payment Slip) တင်ရန်</h2>
            <label>🎬 ဝယ်ယူမည့် Package ရွေးချယ်ပါ:</label>
            <select id="packageSelect">{pkg_options_html}</select>

            <label>📸 ငွေလွှဲပြေစာ ပုံရွေးပါ:</label>
            <input type="file" id="slipFile" accept="image/*" onchange="previewImage(event)">
            <img id="preview" alt="Slip Preview" />
        </div>

        <button class="btn-submit" id="submitBtn" onclick="submitSlip()">✅ ပြေစာ ပေးပို့မည်</button>
        <div class="status-msg" id="statusMsg"></div>

        <script>
            const tg = window.Telegram.WebApp;
            tg.expand();

            function copyText(text) {{
                navigator.clipboard.writeText(text);
                tg.showAlert("အကောင့်နံပါတ် " + text + " ကို Copy ကူးပြီးပါပြီ ✅");
            }}

            function previewImage(event) {{
                const file = event.target.files[0];
                if (file) {{
                    const reader = new FileReader();
                    reader.onload = e => {{
                        const img = document.getElementById('preview');
                        img.src = e.target.result;
                        img.style.display = 'block';
                    }};
                    reader.readAsDataURL(file);
                }}
            }}

            async function submitSlip() {{
                const fileInput = document.getElementById('slipFile');
                const pkgCode = document.getElementById('packageSelect').value;
                const statusMsg = document.getElementById('statusMsg');
                const btn = document.getElementById('submitBtn');

                if (!fileInput.files.length) {{
                    tg.showAlert("⚠️ ကျေးဇူးပြု၍ ငွေလွှဲပြေစာ ပုံကို အရင်ရွေးချယ်ပါ။");
                    return;
                }}

                const user = tg.initDataUnsafe?.user || {{ id: 0, first_name: "Unknown", username: "" }};
                const formData = new FormData();
                formData.append("user_id", user.id);
                formData.append("user_name", [user.first_name, user.last_name].filter(Boolean).join(" "));
                formData.append("username", user.username || "");
                formData.append("package_code", pkgCode);
                formData.append("file", fileInput.files[0]);

                btn.disabled = true;
                btn.innerText = "⏳ ပေးပို့နေပါသည်...";

                try {{
                    const res = await fetch("/api/submit_slip", {{
                        method: "POST",
                        body: formData
                    }});
                    const data = await res.json();
                    if (res.ok) {{
                        statusMsg.innerHTML = "✅ <b>ငွေလွှဲပြေစာ ပေးပို့ပြီးပါပြီ!</b><br>Admin စစ်ဆေးပြီးသည်နှင့် VIP Link ပို့ပေးပါမည်။";
                        setTimeout(() => tg.close(), 2000);
                    }} else {{
                        statusMsg.innerText = "❌ Error: " + (data.detail || "ပေးပို့မှု မအောင်မြင်ပါ");
                        btn.disabled = false;
                        btn.innerText = "✅ ပြေစာ ပေးပို့မည်";
                    }}
                }} catch (err) {{
                    statusMsg.innerText = "❌ Network Error ဖြစ်နေပါသည်။";
                    btn.disabled = false;
                    btn.innerText = "✅ ပြေစာ ပေးပို့မည်";
                }}
            }}
        </script>
    </body>
    </html>
    """


@app.post("/api/submit_slip")
async def api_submit_slip(
    user_id: int = Form(...),
    user_name: str = Form(...),
    username: str = Form(""),
    package_code: str = Form(...),
    file: UploadFile = File(...),
):
  pkg = get_package(package_code)
  if not pkg:
    raise HTTPException(status_code=400, detail="Invalid package selected.")

  ext = os.path.splitext(file.filename or "slip.jpg")[1] or ".jpg"
  temp_path = os.path.join("tmp_slips", f"{uuid.uuid4().hex}{ext}")

  try:
    with open(temp_path, "wb") as f:
      f.write(await file.read())

    sha256_hash, dhash = compute_image_hashes(temp_path)
    duplicate = check_duplicate_slip(sha256_hash, dhash)

    slip_id = create_slip(
        user_id=user_id,
        user_name=user_name or "Customer",
        username=username,
        package_code=pkg["code"],
        package_name=pkg["name"],
        amount=pkg["price"],
        sha256_hash=sha256_hash,
        dhash=dhash,
    )

    uname_str = f"@{username}" if username else "မရှိပါ"
    warning_block = ""
    if duplicate:
      warning_block = (
          "\n🚨🚨 <b>သတိပေးချက်: ဤငွေလွှဲပြေစာကို ယခင်က အသုံးပြုပြီးသား"
          " ဖြစ်နေပါသည်!</b> 🚨🚨\n"
          f"⚠️ ယခင် Order ID: <code>#{duplicate['id']}</code> | အသုံးပြုသူ:"
          f" {duplicate['user_name']} (<code>{duplicate['user_id']}</code>)\n"
          f"⚠️ အချိန်: {duplicate['created_at']} | အခြေအနေ:"
          f" <b>{duplicate['status'].upper()}</b>\n"
      )

    caption = (
        f"🧾 <b>ငွေလွှဲပြေစာ အသစ်ရောက်ရှိပါသည် (#{slip_id})</b>\n"
        f"{warning_block}\n"
        f"👤 <b>Customer:</b> {user_name} ({uname_str})\n"
        f"🆔 <b>User ID:</b> <code>{user_id}</code>\n"
        f"🎬 <b>Package:</b> {pkg['name']}\n"
        f"💰 <b>ကျသင့်ငွေ:</b> {pkg['price']:,} Ks\n"
        f"📱 <b>ပေးပို့သည့်နေရာ:</b> Mini App"
    )

    keyboard = [[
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
    ]]

    async with Bot(token=BOT_TOKEN) as bot:
      with open(temp_path, "rb") as photo_file:
        sent_msg = await bot.send_photo(
            chat_id=ADMIN_ID,
            photo=photo_file,
            caption=caption,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
      # Telegram file_id ကို MongoDB တွင် သိမ်းထားမည် (Restart ကျလည်း စာရင်းစစ် Channel ထံ ပို့နိုင်ရန်)
      if sent_msg.photo:
        update_slip_file_id(slip_id, sent_msg.photo[-1].file_id)

      if user_id > 0:
        await bot.send_message(
            chat_id=user_id,
            text=(
                f"✅ <b>လူကြီးမင်း၏ ငွေလွှဲပြေစာ (#{slip_id}) ကို"
                " လက်ခံရရှိပါသည်။</b>\n"
                f"🎬 ရွေးချယ်ထားသော Package: <b>{pkg['name']}</b>\n"
                "⏳ Admin စစ်ဆေးပြီးသည်နှင့် VIP Link ကို အလိုအလျောက်"
                " ပို့ပေးပါမည် 🙏"
            ),
            parse_mode="HTML",
        )

    return {"ok": True, "slip_id": slip_id}
  finally:
    if os.path.exists(temp_path):
      os.remove(temp_path)


@app.get("/miniapp/posters", response_class=HTMLResponse)
async def posters_miniapp_page():
  posters = get_all_posters()
  bot_username = os.getenv("BOT_USERNAME", "KenBS1_bot")

  cards_html = ""
  if not posters:
    cards_html = (
        '<p style="text-align:center; color:#94a3b8;">လက်ရှိ တင်ထားသော Poster'
        " မရှိသေးပါ။</p>"
    )
  else:
    for p in posters:
      file_id = p.get("file_id", "")
      if not file_id:
        continue
      cards_html += f"""
            <div class="poster-card">
                <img src="/api/tg_photo/{file_id}" alt="Poster" loading="lazy">
                <div class="poster-info">
                    <div class="poster-title">{p['title'] or 'VIP Movie'}</div>
                    <div class="poster-date">📅 {p['created_at']}</div>
                </div>
            </div>
            """

  return f"""
    <!DOCTYPE html>
    <html lang="my">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>🎬 ဝယ်ယူကြည့်ရှုနိုင်သော ဇာတ်လမ်း Poster များ</title>
        <script src="https://telegram.org/js/telegram-web-app.js"></script>
        <style>
            body {{
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                background: #0f172a; color: #f8fafc; margin: 0; padding: 14px;
            }}
            h2 {{ text-align: center; font-size: 18px; color: #38bdf8; margin-bottom: 14px; }}
            .grid {{
                display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px;
            }}
            .poster-card {{
                background: #1e293b; border-radius: 12px; overflow: hidden;
                box-shadow: 0 4px 10px rgba(0,0,0,0.3);
            }}
            .poster-card img {{
                width: 100%; height: 220px; object-fit: cover; display: block;
            }}
            .poster-info {{ padding: 8px 10px; }}
            .poster-title {{ font-size: 13px; font-weight: 600; line-height: 1.3; }}
            .poster-date {{ font-size: 11px; color: #94a3b8; margin-top: 4px; }}
            .buy-bar {{
                position: sticky; bottom: 10px; margin-top: 16px; text-align: center;
            }}
            .buy-btn {{
                display: inline-block; width: 90%; padding: 12px;
                background: #22c55e; color: #fff; text-decoration: none;
                border-radius: 10px; font-weight: bold; font-size: 15px;
            }}
        </style>
    </head>
    <body>
        <h2>🎬 ဝယ်ယူကြည့်ရှုနိုင်သော ဇာတ်လမ်း Poster များ</h2>
        <div class="grid">{cards_html}</div>
        <div class="buy-bar">
            <a class="buy-btn" href="https://t.me/{bot_username}">💎 VIP Member ဝယ်ယူရန်</a>
        </div>
        <script>
            window.Telegram.WebApp.expand();
        </script>
    </body>
    </html>
    """
