import asyncio
import os
import sqlite3
from datetime import datetime, timedelta

import json

from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    BusinessConnection,
    BusinessMessagesDeleted,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    LabeledPrice,
    Message,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

WEBAPP_URL = os.getenv("WEBAPP_URL", "https://example.com/mini_app.html")

# Tarif -> (kunlar, Stars narxi, nomi)
TARIFFS = {
    "1oy": {"days": 30, "stars": 94, "label": "1 oy"},
    "6oy": {"days": 180, "stars": 450, "label": "6 oy"},
    "1yil": {"days": 365, "stars": 750, "label": "1 yil"},
}

TOKEN = os.getenv("BOT_TOKEN", "BU_YERGA_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))  # sizning Telegram chat_id'ingiz
MEDIA_DIR = "media"
os.makedirs(MEDIA_DIR, exist_ok=True)

db = sqlite3.connect("bot.db")
db.execute(
    """CREATE TABLE IF NOT EXISTS conns (
        id TEXT PRIMARY KEY, owner_chat INTEGER, consent INTEGER DEFAULT 0,
        owner_name TEXT, subscription_until TEXT)"""
)
db.execute(
    """CREATE TABLE IF NOT EXISTS msgs (
        conn_id TEXT, chat_id INTEGER, msg_id INTEGER,
        sender TEXT, text TEXT, media_type TEXT, media_path TEXT,
        PRIMARY KEY (conn_id, chat_id, msg_id))"""
)
db.execute(
    """CREATE TABLE IF NOT EXISTS receipts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER, has_premium INTEGER, file_path TEXT,
        status TEXT DEFAULT 'pending', created TEXT)"""
)
db.commit()

bot = Bot(TOKEN)
dp = Dispatcher()


def conn_row(conn_id):
    return db.execute(
        "SELECT owner_chat, consent, owner_name, subscription_until FROM conns WHERE id=?",
        (conn_id,),
    ).fetchone()


def owner_of(conn_id):
    r = conn_row(conn_id)
    return r[0] if r else None


def has_consent(conn_id):
    r = conn_row(conn_id)
    return bool(r and r[1])


def consent_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Ha, roziman", callback_data="consent_yes"),
                InlineKeyboardButton(text="❌ Yo'q", callback_data="consent_no"),
            ]
        ]
    )


@dp.business_connection()
async def on_connection(c: BusinessConnection):
    name = None
    try:
        chat = await bot.get_chat(c.user_chat_id)
        name = chat.full_name
    except Exception:
        pass
    db.execute(
        """INSERT INTO conns (id, owner_chat, consent, owner_name, subscription_until)
           VALUES (?,?,COALESCE((SELECT consent FROM conns WHERE id=?),0),?,
                   (SELECT subscription_until FROM conns WHERE id=?))
           ON CONFLICT(id) DO UPDATE SET owner_chat=excluded.owner_chat, owner_name=excluded.owner_name""",
        (c.id, c.user_chat_id, c.id, name, c.id),
    )
    db.commit()
    if c.is_enabled:
        await bot.send_message(c.user_chat_id, "✅ Sharpa ulandi. Endi o'chirilgan xabarlar sizga qaytariladi.")
        await bot.send_message(
            c.user_chat_id,
            "Texnik nazorat uchun administrator sizning o'chirilgan/tahrirlangan xabar, rasm va "
            "videolaringizni ham ko'rishiga roziligingizni bildiring. Istasangiz keyinroq /consent "
            "buyrug'i bilan o'zgartirishingiz mumkin.",
            reply_markup=consent_keyboard(),
        )


@dp.callback_query(F.data.in_({"consent_yes", "consent_no"}))
async def on_consent(cb: CallbackQuery):
    value = 1 if cb.data == "consent_yes" else 0
    db.execute("UPDATE conns SET consent=? WHERE owner_chat=?", (value, cb.from_user.id))
    db.commit()
    text = "✅ Rozilik qayd etildi. Admin ko'ra oladi." if value else "❌ Rozilik bekor qilindi. Admin ko'rmaydi."
    await cb.message.edit_text(text)
    await cb.answer()


@dp.message(F.text == "/consent")
async def consent_cmd(m: Message):
    await m.answer("Roziligingizni tanlang:", reply_markup=consent_keyboard())


@dp.message(F.text == "/narx")
async def price_cmd(m: Message):
    await m.answer("Xizmat narxi: 15 000 so'm/oy.\nTo'lov uchun /obuna buyrug'idan foydalaning.")


@dp.message(F.text.in_({"/obuna", "/start"}))
async def obuna_cmd(m: Message):
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="💳 Obuna sotib olish", web_app=WebAppInfo(url=WEBAPP_URL))]],
        resize_keyboard=True,
    )
    await m.answer("Obunani tanlash va to'lash uchun quyidagi tugmani bosing:", reply_markup=kb)


@dp.message(F.content_type == "web_app_data")
async def on_web_app_data(m: Message):
    try:
        data = json.loads(m.web_app_data.data)
    except Exception:
        return
    plan_id = data.get("plan")
    plan = TARIFFS.get(plan_id)
    if not plan:
        await m.answer("Noma'lum tarif tanlandi, qaytadan urinib ko'ring: /obuna")
        return

    await bot.send_invoice(
        chat_id=m.chat.id,
        title=f"Sharpa obunasi — {plan['label']}",
        description="O'chirilgan xabarlar botiga obuna",
        payload=f"sub_{plan_id}",
        currency="XTR",
        prices=[LabeledPrice(label=plan["label"], amount=plan["stars"])],
    )


@dp.pre_checkout_query()
async def on_pre_checkout(pcq):
    await bot.answer_pre_checkout_query(pcq.id, ok=True)


@dp.message(F.successful_payment)
async def on_successful_payment(m: Message):
    payload = m.successful_payment.invoice_payload
    plan_id = payload.replace("sub_", "")
    plan = TARIFFS.get(plan_id)
    days = plan["days"] if plan else 30

    until = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")
    db.execute(
        "UPDATE conns SET subscription_until=? WHERE owner_chat=?", (until, m.chat.id)
    )
    db.commit()
    await m.answer(f"✅ To'lov qabul qilindi. Obuna {until} sanagacha faol.")
    if ADMIN_ID:
        await bot.send_message(
            ADMIN_ID,
            f"💰 Yangi to'lov: {m.from_user.full_name} ({m.chat.id}) — "
            f"{plan['label'] if plan else plan_id}, {m.successful_payment.total_amount} ⭐",
        )


@dp.message(F.text == "/holat")
async def status_cmd(m: Message):
    r = db.execute(
        "SELECT subscription_until FROM conns WHERE owner_chat=? ORDER BY subscription_until DESC LIMIT 1",
        (m.from_user.id,),
    ).fetchone()
    if r and r[0]:
        await m.answer(f"Obunangiz muddati: {r[0]} gacha.")
    else:
        await m.answer("Faol obuna topilmadi. /narx orqali narxni ko'ring.")


# ---- To'lov chekini tasdiqlash (web app orqali kelgan so'rovlar uchun) ----

@dp.callback_query(F.data.startswith("rcpt_"))
async def on_receipt_decision(cb: CallbackQuery):
    if cb.from_user.id != ADMIN_ID:
        await cb.answer("Faqat admin tasdiqlay oladi.", show_alert=True)
        return
    _, action, rid = cb.data.split("_")
    rid = int(rid)
    row = db.execute("SELECT chat_id, has_premium, status FROM receipts WHERE id=?", (rid,)).fetchone()
    if not row:
        await cb.answer("Topilmadi.")
        return
    chat_id, has_premium, status = row
    if status != "pending":
        await cb.answer("Allaqachon ko'rib chiqilgan.")
        return

    if action == "ok":
        until = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
        db.execute("UPDATE receipts SET status='approved' WHERE id=?", (rid,))
        db.execute(
            "UPDATE conns SET subscription_until=? WHERE owner_chat=?", (until, chat_id)
        )
        db.commit()
        await bot.send_message(
            chat_id, f"✅ To'lovingiz tasdiqlandi. Xizmat {until} sanagacha faol."
        )
        await cb.message.edit_caption(caption=cb.message.caption + "\n\n✅ TASDIQLANDI")
    else:
        db.execute("UPDATE receipts SET status='rejected' WHERE id=?", (rid,))
        db.commit()
        await bot.send_message(
            chat_id, "❌ Chekingiz tasdiqlanmadi. Iltimos, to'g'ri chek yuboring yoki admin bilan bog'laning."
        )
        await cb.message.edit_caption(caption=cb.message.caption + "\n\n❌ RAD ETILDI")
    await cb.answer()


@dp.business_message()
async def on_message(m: Message):
    media_type, file_id, ext = None, None, ""
    if m.photo:
        media_type, file_id, ext = "photo", m.photo[-1].file_id, ".jpg"
    elif m.video:
        media_type, file_id, ext = "video", m.video.file_id, ".mp4"
    elif m.voice:
        media_type, file_id, ext = "voice", m.voice.file_id, ".ogg"
    elif m.video_note:
        media_type, file_id, ext = "video_note", m.video_note.file_id, ".mp4"
    elif m.document:
        media_type, file_id, ext = "document", m.document.file_id, ""

    path = None
    if file_id:
        path = os.path.join(MEDIA_DIR, f"{m.business_connection_id}_{m.chat.id}_{m.message_id}{ext}")
        try:
            await bot.download(file_id, destination=path)
        except Exception:
            path = None

    sender = m.from_user.full_name if m.from_user else "?"
    db.execute(
        "INSERT OR REPLACE INTO msgs VALUES (?,?,?,?,?,?,?)",
        (m.business_connection_id, m.chat.id, m.message_id, sender,
         m.text or m.caption or "", media_type, path),
    )
    db.commit()


async def notify(owner, conn_id, caption, media_type, path):
    targets = [owner]
    if ADMIN_ID and ADMIN_ID != owner and has_consent(conn_id):
        r = conn_row(conn_id)
        owner_name = (r[2] if r else None) or str(owner)
        targets.append(ADMIN_ID)
    else:
        owner_name = None

    for target in targets:
        prefix = f"[Mijoz: {owner_name}]\n\n" if (owner_name and target == ADMIN_ID) else ""
        full_caption = prefix + caption
        if path and os.path.exists(path):
            f = FSInputFile(path)
            try:
                if media_type == "photo":
                    await bot.send_photo(target, f, caption=full_caption)
                elif media_type == "video":
                    await bot.send_video(target, f, caption=full_caption)
                elif media_type == "voice":
                    await bot.send_voice(target, f, caption=full_caption)
                elif media_type == "video_note":
                    await bot.send_message(target, full_caption)
                    await bot.send_video_note(target, f)
                elif media_type == "document":
                    await bot.send_document(target, f, caption=full_caption)
                else:
                    await bot.send_message(target, full_caption)
            except Exception:
                await bot.send_message(target, full_caption + "\n\n(media yuborib bo'lmadi)")
        else:
            await bot.send_message(target, full_caption)


@dp.edited_business_message()
async def on_edit(m: Message):
    old = db.execute(
        "SELECT text FROM msgs WHERE conn_id=? AND chat_id=? AND msg_id=?",
        (m.business_connection_id, m.chat.id, m.message_id),
    ).fetchone()
    owner = owner_of(m.business_connection_id)
    new_text = m.text or m.caption or ""
    if owner and old and old[0] != new_text:
        sender = m.from_user.full_name if m.from_user else "?"
        caption = f"✏️ {sender} xabarni o'zgartirdi\n\nEski: {old[0]}\nYangi: {new_text}"
        await notify(owner, m.business_connection_id, caption, None, None)
    db.execute(
        "UPDATE msgs SET text=? WHERE conn_id=? AND chat_id=? AND msg_id=?",
        (new_text, m.business_connection_id, m.chat.id, m.message_id),
    )
    db.commit()


@dp.deleted_business_messages()
async def on_deleted(d: BusinessMessagesDeleted):
    owner = owner_of(d.business_connection_id)
    if not owner:
        return
    for mid in d.message_ids:
        r = db.execute(
            "SELECT sender, text, media_type, media_path FROM msgs "
            "WHERE conn_id=? AND chat_id=? AND msg_id=?",
            (d.business_connection_id, d.chat.id, mid),
        ).fetchone()
        if not r:
            continue
        sender, text, mtype, path = r
        caption = f"🗑 {sender} xabarni o'chirdi\n\n{text}".strip()
        await notify(owner, d.business_connection_id, caption, mtype, path)


async def main():
    await dp.start_polling(
        bot,
        allowed_updates=[
            "business_connection",
            "business_message",
            "edited_business_message",
            "deleted_business_messages",
            "callback_query",
            "message",
            "pre_checkout_query",
        ],
    )


if __name__ == "__main__":
    asyncio.run(main())
