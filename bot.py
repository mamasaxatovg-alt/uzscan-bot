import os
import json
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import (Message, CallbackQuery, FSInputFile,
                           InlineKeyboardMarkup, InlineKeyboardButton)
from aiohttp import web

import firebase_admin
from firebase_admin import credentials, firestore

logging.basicConfig(level=logging.INFO)

# ====== SOZLAMALAR ======
BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])

# Karta ma'lumotlari (xohlasangiz Render Environment'da o'zgartirasiz)
CARD_HUMO = os.environ.get("CARD_HUMO", "9860 1301 5026 7149")
CARD_UZCARD = os.environ.get("CARD_UZCARD", "6262 5707 8495 2246")
CARD_NAME = os.environ.get("CARD_NAME", "MAMASOXATOV GOFUR")
CARD_IMG = "card.jpg"  # repo ildizidagi rasm

PRICE_YEARLY = "99 000"
PRICE_LIFETIME = "149 000"  # 🔥 Asoschilar aksiyasi (odatda 249 000)

# ====== FIREBASE ======
cred = credentials.Certificate(json.loads(os.environ["FIREBASE_CREDENTIALS"]))
firebase_admin.initialize_app(cred)
db = firestore.client()

bot = Bot(BOT_TOKEN)
dp = Dispatcher()

# Foydalanuvchi holati: chat_id -> {"code": ..., "plan": ...}
pending = {}

PLAN_NAMES = {"yearly": f"🥇 Yillik — {PRICE_YEARLY} so'm",
              "lifetime": f"💎 Lifetime — {PRICE_LIFETIME} so'm"}


def tariff_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=PLAN_NAMES["yearly"],
                              callback_data="plan:yearly")],
        [InlineKeyboardButton(text=PLAN_NAMES["lifetime"] + " 🔥",
                              callback_data="plan:lifetime")],
    ])


# ====== /start (ilovadan deep link bilan keladi) ======
@dp.message(CommandStart())
async def cmd_start(m: Message, command: CommandObject):
    code = (command.args or "").strip().upper()
    if code.startswith("SKN-") and len(code) == 8:
        await register_code(m, code)
    else:
        await m.answer(
            "👋 Assalomu alaykum! Bu — <b>UzScan Premium</b> boti.\n\n"
            "Iltimos, ilovadagi <b>Premium → «Telegram botga o'tish»</b> "
            "tugmasi orqali kiring — kodingiz avtomatik keladi.\n\n"
            "Yoki shaxsiy kodingizni yozib yuboring (masalan: SKN-A7K2)",
            parse_mode="HTML")


# ====== Kodni qo'lda yozsa ham qabul qilamiz ======
@dp.message(F.text.regexp(r"^[Ss][Kk][Nn]-[A-Za-z0-9]{4}$"))
async def manual_code(m: Message):
    await register_code(m, m.text.strip().upper())


async def register_code(m: Message, code: str):
    pending[m.chat.id] = {"code": code, "plan": None}
    try:
        db.collection("users").document(code).set({
            "tgChatId": m.chat.id,
            "tgUsername": m.from_user.username or "",
        }, merge=True)
    except Exception as e:
        logging.error(f"Firestore yozish xatosi: {e}")
    await m.answer(
        f"✅ Kodingiz qabul qilindi: <b>{code}</b>\n\n"
        "Endi tarifni tanlang:",
        parse_mode="HTML", reply_markup=tariff_kb())


# ====== Tarif tanlandi → 🖼 KARTA RASMI + MA'LUMOTLAR ======
@dp.callback_query(F.data.startswith("plan:"))
async def choose_plan(cq: CallbackQuery):
    st = pending.get(cq.message.chat.id)
    if not st:
        await cq.answer("Avval kodingizni yuboring", show_alert=True)
        return
    plan = cq.data.split(":")[1]
    st["plan"] = plan
    price = PRICE_YEARLY if plan == "yearly" else PRICE_LIFETIME

    caption = (
        f"📦 Tanlandi: <b>{PLAN_NAMES[plan]}</b>\n"
        f"💰 To'lov summasi: <b>{price} so'm</b>\n"
        f"➖➖➖➖➖➖➖➖➖➖\n"
        f"💳 <b>To'lov uchun kartalar:</b>\n\n"
        f"🟡 HUMO:\n<code>{CARD_HUMO}</code>\n\n"
        f"🔵 UZCARD:\n<code>{CARD_UZCARD}</code>\n\n"
        f"👤 <b>{CARD_NAME}</b>\n"
        f"➖➖➖➖➖➖➖➖➖➖\n"
        f"📸 To'lovni amalga oshirib, <b>chek rasmini</b> shu yerga yuboring\n\n"
        f"💡 Karta raqamiga bossangiz — nusxalanadi"
    )
    try:
        await cq.message.answer_photo(FSInputFile(CARD_IMG),
                                      caption=caption, parse_mode="HTML")
        await cq.message.delete()
    except Exception as e:
        logging.error(f"card.jpg yuborilmadi: {e}")
        await cq.message.edit_text(caption, parse_mode="HTML")
    await cq.answer()


# ====== Chek keldi (rasm yoki fayl) ======
@dp.message(F.photo | F.document)
async def got_receipt(m: Message):
    st = pending.get(m.chat.id)
    if not st or not st.get("plan"):
        await m.answer("Iltimos, avval ilovadagi Premium bo'limidan kirib, "
                       "tarifni tanlang 🙂")
        return
    code, plan = st["code"], st["plan"]
    price = PRICE_YEARLY if plan == "yearly" else PRICE_LIFETIME
    uname = f"@{m.from_user.username}" if m.from_user.username else "username yo'q"

    caption = (f"🆕 <b>Yangi to'lov cheki</b>\n\n"
               f"🔑 Kod: <code>{code}</code>\n"
               f"📦 Tarif: {PLAN_NAMES[plan]}\n"
               f"💰 Summa: {price} so'm\n"
               f"👤 {uname} (id: {m.chat.id})")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Yillik berish",
                              callback_data=f"ok:yearly:{code}:{m.chat.id}"),
         InlineKeyboardButton(text="✅ Lifetime berish",
                              callback_data=f"ok:lifetime:{code}:{m.chat.id}")],
        [InlineKeyboardButton(text="❌ Rad etish",
                              callback_data=f"no:{code}:{m.chat.id}")],
    ])
    file_id = m.photo[-1].file_id if m.photo else m.document.file_id
    if m.photo:
        await bot.send_photo(ADMIN_ID, file_id, caption=caption,
                             parse_mode="HTML", reply_markup=kb)
    else:
        await bot.send_document(ADMIN_ID, file_id, caption=caption,
                                parse_mode="HTML", reply_markup=kb)
    await m.answer("✅ Chek qabul qilindi!\n\n"
                   "Admin tekshirmoqda — tasdiqlangach shu yerda xabar "
                   "olasiz (odatda bir necha daqiqa) ⏳")


# ====== ADMIN: bir bosishli tasdiqlash ======
@dp.callback_query(F.data.startswith("ok:"))
async def approve(cq: CallbackQuery):
    if cq.from_user.id != ADMIN_ID:
        await cq.answer("⛔ Bu tugma faqat admin uchun", show_alert=True)
        return
    _, plan, code, user_chat = cq.data.split(":")
    until = None if plan == "lifetime" else \
        datetime.now(timezone.utc) + timedelta(days=365)
    try:
        db.collection("users").document(code).set({
            "premium": True,
            "plan": plan,
            "premiumUntil": until,
            "approvedAt": firestore.SERVER_TIMESTAMP,
        }, merge=True)
    except Exception as e:
        await cq.answer(f"Firestore xatosi: {e}", show_alert=True)
        return
    await cq.message.edit_caption(
        caption=(cq.message.caption or "") +
        f"\n\n✅ <b>TASDIQLANDI</b> — {PLAN_NAMES[plan]}",
        parse_mode="HTML")
    try:
        await bot.send_message(
            int(user_chat),
            "🎉 <b>Tabriklaymiz! Premium faollashtirildi!</b>\n\n"
            "Ilovaga qayting — hammasi o'zi ochiladi ⚡\n"
            "(Ochilmasa: Premium bo'limida «To'lovni tekshirish» bosing)",
            parse_mode="HTML")
    except Exception:
        pass
    await cq.answer("✅ Berildi!")


@dp.callback_query(F.data.startswith("no:"))
async def reject(cq: CallbackQuery):
    if cq.from_user.id != ADMIN_ID:
        await cq.answer("⛔ Bu tugma faqat admin uchun", show_alert=True)
        return
    _, code, user_chat = cq.data.split(":")
    await cq.message.edit_caption(
        caption=(cq.message.caption or "") + "\n\n❌ <b>RAD ETILDI</b>",
        parse_mode="HTML")
    try:
        await bot.send_message(
            int(user_chat),
            "❌ Kechirasiz, chek tasdiqlanmadi.\n"
            "To'lov summasi yoki chek noto'g'ri bo'lishi mumkin. "
            "Qayta urinib ko'ring yoki savolingizni shu yerga yozing.")
    except Exception:
        pass
    await cq.answer("Rad etildi")


# ====== Render uchun kichik veb-server ======
async def health(request):
    return web.Response(text="UzScan bot ishlayapti ✅")


async def main():
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    await web.TCPSite(runner, "0.0.0.0", port).start()
    logging.info("UzScan bot ishga tushdi 🚀")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
