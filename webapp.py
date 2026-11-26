import os
import sqlite3
from datetime import datetime

import requests
from flask import Flask, render_template_string, request

BOT_TOKEN = os.getenv("BOT_TOKEN", "BU_YERGA_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID", "0")
UPLOAD_DIR = "media/receipts"
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = Flask(__name__)
db = sqlite3.connect("bot.db", check_same_thread=False)
db.execute(
    """CREATE TABLE IF NOT EXISTS receipts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER, has_premium INTEGER, file_path TEXT,
        status TEXT DEFAULT 'pending', created TEXT)"""
)
db.commit()

PAGE = """
<!doctype html>
<html lang="uz">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Obuna to'lovi</title>
<style>
  body { font-family: -apple-system, sans-serif; max-width: 420px; margin: 40px auto; padding: 0 16px; color: #222; }
  h1 { font-size: 22px; }
  .price { font-size: 32px; font-weight: 700; margin: 8px 0 20px; }
  .card { background: #f5f5f7; border-radius: 12px; padding: 20px; margin-bottom: 16px; }
  label { display: block; margin: 14px 0 6px; font-weight: 600; font-size: 14px; }
  input[type=text], input[type=file] { width: 100%; padding: 10px; border-radius: 8px; border: 1px solid #ccc; box-sizing: border-box; }
  .radio-row { display: flex; gap: 12px; }
  .radio-row label { font-weight: 400; display: flex; align-items: center; gap: 6px; }
  button { width: 100%; padding: 14px; background: #0b84ff; color: #fff; border: none; border-radius: 10px; font-size: 16px; font-weight: 600; margin-top: 20px; }
  .note { font-size: 13px; color: #666; margin-top: 10px; }
  .success { background: #e6f9ec; color: #0a7a35; padding: 16px; border-radius: 10px; }
</style>
</head>
<body>
  <h1>O'chirilgan xabarlar boti — obuna</h1>
  <div class="price">15 000 so'm / oy</div>

  {% if sent %}
    <div class="success">✅ Chekingiz qabul qilindi. Admin tasdiqlagach, botdan xabar keladi.</div>
  {% else %}
  <form method="post" enctype="multipart/form-data">
    <div class="card">
      <label>Telegram chat ID yoki @username</label>
      <input type="text" name="chat_id" placeholder="Masalan: 123456789" required>
      <div class="note">Buni @userinfobot orqali bilib olishingiz mumkin.</div>

      <label>Telegram Premium bormi?</label>
      <div class="radio-row">
        <label><input type="radio" name="has_premium" value="1" required> Ha</label>
        <label><input type="radio" name="has_premium" value="0"> Yo'q</label>
      </div>
      <div class="note">Premium bo'lmasa, qo'shimcha $4/oy to'lov kerak bo'ladi.</div>

      <label>To'lov cheki (rasm)</label>
      <input type="file" name="receipt" accept="image/*" required>
    </div>
    <button type="submit">Yuborish</button>
  </form>
  {% endif %}
</body>
</html>
"""


@app.route("/", methods=["GET", "POST"])
def index():
    sent = False
    if request.method == "POST":
        chat_id_raw = request.form.get("chat_id", "").strip()
        has_premium = request.form.get("has_premium", "0")
        file = request.files.get("receipt")

        try:
            chat_id = int(chat_id_raw)
        except ValueError:
            return render_template_string(PAGE, sent=False), 400

        if not file:
            return render_template_string(PAGE, sent=False), 400

        filename = f"{chat_id}_{int(datetime.now().timestamp())}.jpg"
        path = os.path.join(UPLOAD_DIR, filename)
        file.save(path)

        cur = db.execute(
            "INSERT INTO receipts (chat_id, has_premium, file_path, status, created) VALUES (?,?,?,?,?)",
            (chat_id, int(has_premium), path, "pending", datetime.now().isoformat()),
        )
        db.commit()
        receipt_id = cur.lastrowid

        notify_admin(receipt_id, chat_id, has_premium, path)
        sent = True

    return render_template_string(PAGE, sent=sent)


def notify_admin(receipt_id, chat_id, has_premium, path):
    """Adminga chekni yuboradi, tugmalar bilan tasdiqlash imkonini beradi."""
    caption = (
        f"💳 Yangi to'lov cheki\n"
        f"Mijoz chat_id: {chat_id}\n"
        f"Premium: {'Ha' if has_premium == '1' else \"Yo'q (+$4)\"}"
    )
    keyboard = {
        "inline_keyboard": [[
            {"text": "✅ Tasdiqlash", "callback_data": f"rcpt_ok_{receipt_id}"},
            {"text": "❌ Rad etish", "callback_data": f"rcpt_no_{receipt_id}"},
        ]]
    }
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto"
    with open(path, "rb") as f:
        requests.post(
            url,
            data={"chat_id": ADMIN_ID, "caption": caption, "reply_markup": str(keyboard).replace("'", '"')},
            files={"photo": f},
            timeout=15,
        )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
