import asyncio
import logging
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from pyrogram import Client, filters, idle
from pyrogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from quizbot.database.db import close_db, get_db
from quizbot.shared import config

logger = logging.getLogger("quizbot.single_bot")

ACTIVE_RUNS: dict[int, dict[str, Any]] = {}
SCHEDULED_TASKS: dict[int, asyncio.Task[Any]] = {}
CHAT_SETTINGS: dict[int, dict[str, Any]] = {}
ACTIVE_BUTTON_POLLS: dict[str, dict[str, Any]] = {}
PENDING_CREATIONS: dict[int, dict[str, Any]] = {}


def _owner_id() -> int:
    raw = getattr(config, "OWNER_ID", None) or os.getenv("OWNER_ID") or "8283878643"
    try:
        return int(raw)
    except Exception:
        return 8283878643


def _get_chat_cfg(chat_id: int) -> dict[str, Any]:
    return CHAT_SETTINGS.setdefault(
        chat_id,
        {
            "delay": 7,
            "auto_stop_sec": 0,
            "saved_folders": {},
        },
    )


def _parse_duration_seconds(text: str) -> int:
    m = re.search(r"(\d+)\s*([smh])?", text.lower())
    if not m:
        return 0
    val = int(m.group(1))
    unit = m.group(2) or "s"
    if unit == "m":
        return val * 60
    if unit == "h":
        return val * 3600
    return val


async def _is_admin_or_owner(user_id: int) -> bool:
    if user_id == _owner_id():
        return True
    doc = await get_db().collection("users").find_one({"user_id": user_id})
    return bool(doc and (doc.get("is_admin") or doc.get("role") == "admin"))


async def _is_banned(user_id: int) -> bool:
    if user_id == _owner_id():
        return False
    doc = await get_db().collection("users").find_one({"user_id": user_id})
    return bool(doc and doc.get("is_banned"))


def _parse_questions_from_text(raw_text: str) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    blocks = [b.strip() for b in re.split(r"\n\s*\n+", raw_text.strip()) if b.strip()]

    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 3:
            continue

        q_line = re.sub(r"^(?:Q(?:uestion)?\s*\d+[\).\:-]?|\d+[\).\:-])\s*", "", lines[0], flags=re.I).strip()
        options: list[str] = []
        answer_idx = 0
        explanation = ""

        for ln in lines[1:]:
            ans_match = re.match(r"^(?:ans(?:wer)?|correct|सही\s*उत्तर|उत्तर)\s*[:=\-]\s*(.+)$", ln, flags=re.I)
            exp_match = re.match(r"^(?:exp(?:lanation)?|explain|व्याख्या|कारण)\s*[:=\-]\s*(.+)$", ln, flags=re.I)
            opt_match = re.match(r"^[\(\[]?([A-Fa-f1-6])[\)\].:-]\s*(.+)$", ln)

            if ans_match:
                raw_ans = ans_match.group(1).strip()
                letter_map = {"A": 0, "B": 1, "C": 2, "D": 3, "E": 4, "F": 5, "1": 0, "2": 1, "3": 2, "4": 3, "5": 4, "6": 5}
                up = raw_ans.upper()
                if up in letter_map:
                    answer_idx = letter_map[up]
                else:
                    for idx_o, opt_val in enumerate(options):
                        if opt_val.strip().lower() == raw_ans.lower():
                            answer_idx = idx_o
                            break
            elif exp_match:
                explanation = exp_match.group(1).strip()
            elif opt_match:
                options.append(opt_match.group(2).strip())

        if len(options) >= 2:
            if not (0 <= answer_idx < len(options)):
                answer_idx = 0
            questions.append(
                {
                    "question": q_line,
                    "options": options[:6],
                    "correct_option_id": answer_idx,
                    "explanation": explanation or f"Sahi uttar: {options[answer_idx]}",
                }
            )

    return questions


async def _save_quiz_to_db(title: str, owner_id: int, questions: list[dict[str, Any]], folder: str | None = None) -> Any:
    res = await get_db().collection("quizzes").insert_one(
        {
            "title": title,
            "name": title,
            "owner_id": owner_id,
            "folder": folder,
            "questions": questions,
            "created_at": int(time.time()),
        }
    )
    return getattr(res, "inserted_id", None)


async def _record_score(user_id: int, name: str, delta: int, correct: bool) -> dict[str, Any]:
    users_col = get_db().collection("users")
    existing = await users_col.find_one({"user_id": user_id}) or {}
    prev_score = int(existing.get("score", 0))
    prev_streak = int(existing.get("streak", 0))
    prev_correct = int(existing.get("correct_count", 0))
    prev_total = int(existing.get("total_attempts", 0))

    new_streak = (prev_streak + 1) if correct else 0
    bonus = 2 if (correct and new_streak >= 3) else 0
    new_score = max(0, prev_score + delta + bonus)

    await users_col.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "user_id": user_id,
                "first_name": name or existing.get("first_name") or str(user_id),
                "score": new_score,
                "streak": new_streak,
                "correct_count": prev_correct + (1 if correct else 0),
                "total_attempts": prev_total + 1,
            }
        },
        upsert=True,
    )
    return {"score": new_score, "streak": new_streak, "bonus": bonus}


async def _get_latest_quiz() -> dict[str, Any] | None:
    docs = await get_db().collection("quizzes").find({}).sort("_id", -1).limit(1).to_list(1)
    if not docs:
        return None
    doc = docs[0]
    questions = doc.get("questions") or doc.get("items") or []
    if not isinstance(questions, list) or not questions:
        return None
    return {
        "id": doc.get("_id"),
        "title": doc.get("title") or doc.get("name") or f"Quiz #{doc.get('_id')}",
        "questions": questions,
    }


def _extract_question_fields(q: dict[str, Any], idx: int) -> tuple[str, list[str], int, str]:
    q_text = str(q.get("question") or q.get("text") or q.get("q") or f"Question {idx}").strip()
    raw_opts = q.get("options") or q.get("choices") or []
    options = [str(o).strip() for o in raw_opts if str(o).strip()][:6]
    while len(options) < 2:
        options.append(f"Option {len(options) + 1}")

    correct_idx = q.get("correct_option_id")
    if correct_idx is None:
        correct_idx = q.get("correct_index")
    if correct_idx is None and "answer" in q:
        ans = q.get("answer")
        if isinstance(ans, int):
            correct_idx = ans
        elif isinstance(ans, str):
            up = ans.strip().upper()
            letter_map = {"A": 0, "B": 1, "C": 2, "D": 3, "E": 4, "F": 5, "1": 0, "2": 1, "3": 2, "4": 3}
            if up in letter_map:
                correct_idx = letter_map[up]
            else:
                for i, opt in enumerate(options):
                    if opt.strip().upper() == up:
                        correct_idx = i
                        break
    if not isinstance(correct_idx, int) or not (0 <= correct_idx < len(options)):
        correct_idx = 0

    explanation = str(q.get("explanation") or q.get("explain") or f"सही उत्तर: {options[correct_idx]}").strip()
    return q_text, options, correct_idx, explanation


def _build_question_markup(run_id: str, q_idx: int, options: list[str], votes: dict[int, int]) -> InlineKeyboardMarkup:
    total_votes = len(votes)
    counts = [0] * len(options)
    for chosen in votes.values():
        if 0 <= chosen < len(options):
            counts[chosen] += 1

    labels = ["A", "B", "C", "D", "E", "F"]
    rows: list[list[InlineKeyboardButton]] = []
    for i, opt in enumerate(options):
        pct = int(round((counts[i] / total_votes) * 100)) if total_votes > 0 else 0
        text = f"{labels[i]}. {opt}" if total_votes == 0 else f"{labels[i]}. {opt} ({pct}%)"
        rows.append([InlineKeyboardButton(text[:64], callback_data=f"qz|{run_id}|{q_idx}|{i}")])
    return InlineKeyboardMarkup(rows)


async def _execute_timed_quiz(client: Client, chat_id: int) -> None:
    cfg = _get_chat_cfg(chat_id)
    delay = max(3, min(30, int(cfg.get("delay", 7) or 7)))
    auto_stop_sec = int(cfg.get("auto_stop_sec", 0) or 0)
    start_ts = time.monotonic()

    quiz = await _get_latest_quiz()
    if not quiz:
        await client.send_message(chat_id, "कोई सेव किया हुआ क्विज़ नहीं मिला। पहले <code>/create</code> से क्विज़ बनाएं।")
        ACTIVE_RUNS.pop(chat_id, None)
        return

    run_id = f"{chat_id}_{int(time.time())}"
    ACTIVE_RUNS[chat_id] = {"mode": "timed", "paused": False, "stopped": False, "run_id": run_id}
    questions = quiz["questions"]

    await client.send_message(
        chat_id,
        f"<b>क्विज़ शुरू:</b> {quiz['title']}\n"
        f"<b>सवाल:</b> {len(questions)} | <b>डिले:</b> {delay}s"
        + (f" | <b>ऑटो-स्टॉप:</b> {auto_stop_sec}s" if auto_stop_sec > 0 else ""),
    )

    try:
        for idx, q in enumerate(questions, start=1):
            if auto_stop_sec > 0 and (time.monotonic() - start_ts) >= auto_stop_sec:
                await client.send_message(chat_id, "<b>समय समाप्त! क्विज़ ऑटो-स्टॉप हो गया।</b>")
                break

            while ACTIVE_RUNS.get(chat_id, {}).get("paused"):
                await asyncio.sleep(1)
            if ACTIVE_RUNS.get(chat_id, {}).get("stopped"):
                await client.send_message(chat_id, "<b>क्विज़ रोक दिया गया है।</b>")
                break

            q_text, options, correct_idx, explanation = _extract_question_fields(q, idx)
            poll_key = f"{run_id}_{idx}"
            ACTIVE_BUTTON_POLLS[poll_key] = {
                "options": options,
                "correct_idx": correct_idx,
                "explanation": explanation,
                "votes": {},
                "wrong_users": {},
                "msg": None,
            }

            sent_msg = await client.send_message(
                chat_id,
                f"<b>सवाल {idx}/{len(questions)}.</b> {q_text}\n\n"
                f"<i>किसी भी विकल्प पर क्लिक करें (ऑटो-सिलेक्ट बंद है)।</i>",
                reply_markup=_build_question_markup(run_id, idx, options, {}),
            )
            ACTIVE_BUTTON_POLLS[poll_key]["msg"] = sent_msg

            elapsed = 0.0
            while elapsed < delay:
                if ACTIVE_RUNS.get(chat_id, {}).get("stopped"):
                    break
                if auto_stop_sec > 0 and (time.monotonic() - start_ts) >= auto_stop_sec:
                    break
                if ACTIVE_RUNS.get(chat_id, {}).get("paused"):
                    await asyncio.sleep(0.5)
                    continue
                await asyncio.sleep(0.5)
                elapsed += 0.5

            if ACTIVE_RUNS.get(chat_id, {}).get("stopped"):
                await client.send_message(chat_id, "<b>क्विज़ रोक दिया गया है।</b>")
                break
            if auto_stop_sec > 0 and (time.monotonic() - start_ts) >= auto_stop_sec:
                await client.send_message(chat_id, "<b>समय समाप्त! क्विज़ ऑटो-स्टॉप हो गया।</b>")
                break

            poll_data = ACTIVE_BUTTON_POLLS.pop(poll_key, None)
            if poll_data:
                lines = [
                    f"<b>सवाल {idx} परिणाम:</b> सही उत्तर — <b>{options[correct_idx]}</b>",
                    f"<b>व्याख्या:</b> {explanation}",
                ]
                wrong_users = poll_data["wrong_users"]
                if wrong_users:
                    wrong_names = ", ".join(list(dict.fromkeys(wrong_users.values()))[:8])
                    lines.append(f"❌ <b>ग़लत जवाब देने वाले:</b> {wrong_names}")
                lines.append(f"👥 <b>कुल वोट:</b> {len(poll_data['votes'])}")
                await client.send_message(chat_id, "\n".join(lines))
        else:
            await client.send_message(
                chat_id,
                "🎉🎊✨ <b>क्विज़ पूरा हुआ!</b> टॉप स्कोर देखने के लिए <code>/leaderboard</code> चलाएं।",
            )
    finally:
        ACTIVE_RUNS.pop(chat_id, None)
        for k in [key for key in ACTIVE_BUTTON_POLLS if key.startswith(f"{run_id}_")]:
            ACTIVE_BUTTON_POLLS.pop(k, None)


async def _execute_live_poll_quiz(client: Client, chat_id: int) -> None:
    cfg = _get_chat_cfg(chat_id)
    delay = max(4, min(60, int(cfg.get("delay", 8) or 8)))
    auto_stop_sec = int(cfg.get("auto_stop_sec", 0) or 0)
    start_ts = time.monotonic()

    quiz = await _get_latest_quiz()
    if not quiz:
        await client.send_message(chat_id, "कोई सेव किया हुआ क्विज़ नहीं मिला। पहले <code>/create</code> से क्विज़ बनाएं।")
        ACTIVE_RUNS.pop(chat_id, None)
        return

    ACTIVE_RUNS[chat_id] = {"mode": "poll", "paused": False, "stopped": False}
    questions = quiz["questions"]
    await client.send_message(
        chat_id,
        f"<b>लाइव पोल क्विज़ शुरू:</b> {quiz['title']}\n"
        f"<b>सवाल:</b> {len(questions)} | <b>अंतराल:</b> {delay}s",
    )

    try:
        for idx, q in enumerate(questions, start=1):
            if auto_stop_sec > 0 and (time.monotonic() - start_ts) >= auto_stop_sec:
                await client.send_message(chat_id, "<b>समय समाप्त! लाइव पोल क्विज़ ऑटो-स्टॉप हो गया।</b>")
                break

            while ACTIVE_RUNS.get(chat_id, {}).get("paused"):
                await asyncio.sleep(1)
            if ACTIVE_RUNS.get(chat_id, {}).get("stopped"):
                await client.send_message(chat_id, "<b>लाइव पोल क्विज़ बंद कर दिया गया।</b>")
                break

            q_text, options, correct_idx, explanation = _extract_question_fields(q, idx)
            await client.send_poll(
                chat_id=chat_id,
                question=f"सवाल {idx}/{len(questions)}. {q_text[:250]}",
                options=[o[:95] for o in options[:10]],
                is_anonymous=False,
                type="quiz",
                correct_option_id=correct_idx,
                explanation=explanation[:190],
            )
            await asyncio.sleep(delay)
        else:
            await client.send_message(chat_id, "🎉 <b>लाइव पोल क्विज़ पूरा हो गया!</b>")
    finally:
        ACTIVE_RUNS.pop(chat_id, None)


def build_single_bot_client() -> Client:
    token = (
        getattr(config, "BOT_TOKEN", "")
        or os.getenv("BOT_TOKEN", "")
        or getattr(config, "CREATOR_BOT_TOKEN", "")
        or os.getenv("CREATOR_BOT_TOKEN", "")
    )
    api_id = int(getattr(config, "API_ID", 0) or os.getenv("API_ID", "0") or 0)
    api_hash = getattr(config, "API_HASH", "") or os.getenv("API_HASH", "")

    if not token:
        raise RuntimeError("BOT_TOKEN सेट नहीं है।")
    if not api_id or not api_hash:
        raise RuntimeError("API_ID या API_HASH सेट नहीं है।")

    workdir = "/tmp/sessions" if os.path.isdir("/tmp") else "sessions"
    os.makedirs(workdir, exist_ok=True)

    app = Client(
        name="sanskari_single_bot",
        api_id=api_id,
        api_hash=api_hash,
        bot_token=token,
        workdir=workdir,
    )

    @app.on_callback_query(filters.regex(r"^qz\|"))
    async def _option_callback(_client: Client, cb: CallbackQuery) -> None:
        uid = cb.from_user.id if cb.from_user else 0
        if await _is_banned(uid):
            await cb.answer("आप ब्लॉक हैं।", show_alert=True)
            return

        parts = (cb.data or "").split("|")
        if len(parts) != 4:
            await cb.answer()
            return

        _, run_id, q_idx_s, chosen_s = parts
        poll_key = f"{run_id}_{q_idx_s}"
        poll_data = ACTIVE_BUTTON_POLLS.get(poll_key)
        if not poll_data:
            await cb.answer("यह सवाल समाप्त हो चुका है।", show_alert=False)
            return

        if uid in poll_data["votes"]:
            await cb.answer("आपका जवाब पहले ही दर्ज हो चुका है।", show_alert=False)
            return

        chosen_idx = int(chosen_s)
        correct_idx = int(poll_data["correct_idx"])
        options = poll_data["options"]
        explanation = poll_data["explanation"]
        full_name = (
            f"{cb.from_user.first_name or ''} {cb.from_user.last_name or ''}".strip()
            if cb.from_user
            else str(uid)
        ) or str(uid)

        poll_data["votes"][uid] = chosen_idx
        if chosen_idx == correct_idx:
            res = await _record_score(uid, full_name, 10, True)
            streak_txt = f" | 🔥 {res['streak']}x स्ट्रीक" if res["streak"] >= 2 else ""
            bonus_txt = f" (+{res['bonus']} बोनस)" if res["bonus"] > 0 else ""
            await cb.answer(
                f"🎉🎊 सही जवाब! +10 अंक{bonus_txt}{streak_txt} | कुल: {res['score']}",
                show_alert=True,
            )
        else:
            poll_data["wrong_users"][uid] = full_name
            await _record_score(uid, full_name, 0, False)
            await cb.answer(
                f"❌ ग़लत! सही उत्तर: {options[correct_idx]}\n💡 {explanation[:140]}",
                show_alert=True,
            )

        msg: Message | None = poll_data.get("msg")
        if msg:
            try:
                await msg.edit_reply_markup(
                    reply_markup=_build_question_markup(run_id, int(q_idx_s), options, poll_data["votes"])
                )
            except Exception:
                pass

    @app.on_message(filters.command("start"))
    async def _start_cmd(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if await _is_banned(uid):
            return
        await message.reply_text(
            "<b>संस्कारी ज्ञानशाला क्विज़ बॉट</b> तैयार है!\n\n"
            "• <code>/create</code> — नया क्विज़ बनाएं या <code>.txt</code> फ़ाइल भेजें\n"
            "• <code>/startquiz</code> — डिले के साथ क्विज़ (पार्टी पॉपअप + बिना ऑटो-सिलेक्ट के)\n"
            "• <code>/livequiz</code> — लाइव पोल क्विज़\n"
            "• <code>/time</code> — ऑटो-स्टॉप समय सेट करें\n"
            "• <code>/schedule</code> — ऑटो-स्टार्ट समय सेट करें\n"
            "• <code>/help</code> — सभी कमांड्स देखें"
        )

    @app.on_message(filters.command("create"))
    async def _create_cmd(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if await _is_banned(uid):
            return
        PENDING_CREATIONS[message.chat.id] = {"step": "awaiting_title", "owner_id": uid}
        await message.reply_text(
            "कृपया अपने नए क्विज़ का <b>नाम</b> भेजें।\n"
            "रद्द करने के लिए <code>/cancel</code> भेजें।"
        )

    @app.on_message(filters.command("cancel"))
    async def _cancel_cmd(_client: Client, message: Message) -> None:
        PENDING_CREATIONS.pop(message.chat.id, None)
        sched = SCHEDULED_TASKS.pop(message.chat.id, None)
        if sched and not sched.done():
            sched.cancel()
        await message.reply_text("चल रही प्रक्रिया / शेड्यूल रद्द कर दिया गया है।")

    @app.on_message(filters.document)
    async def _doc_handler(client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if await _is_banned(uid):
            return
        doc = message.document
        if not doc:
            return

        temp_dir = Path("/tmp/quiz_temp") if os.path.isdir("/tmp") else Path("quiz_temp")
        temp_dir.mkdir(parents=True, exist_ok=True)
        status_msg = await message.reply_text("⏳ प्रोसेस हो रहा है...")
        local_path: str | None = None

        try:
            local_path = await client.download_media(message, file_name=str(temp_dir / (doc.file_name or "quiz.txt")))
            if not local_path or not os.path.exists(local_path):
                await status_msg.edit_text("फ़ाइल डाउनलोड नहीं हो सकी।")
                return

            with open(local_path, "r", encoding="utf-8", errors="replace") as f:
                raw_text = f.read()

            questions = _parse_questions_from_text(raw_text)
            if not questions:                await status_msg.edit_text("फ़ाइल से कोई मान्य प्रश्न नहीं मिल पाया।")
                return

            state = PENDING_CREATIONS.pop(message.chat.id, None)
            title = (
                (state or {}).get("title")
                or Path(doc.file_name or "Quiz").stem.replace("_", " ").strip()
            )
            q_id = await _save_quiz_to_db(title, uid, questions)
            await status_msg.edit_text(
                f"✅ <b>क्विज़ सेव हो गया!</b>\n"
                f"• नाम: <b>{title}</b>\n"
                f"• आईडी: <code>{q_id}</code>\n"
                f"• कुल प्रश्न: <b>{len(questions)}</b>\n"
                f"चलाने के लिए <code>/startquiz</code> या <code>/livequiz</code> भेजें।"
            )
        finally:
            if local_path and os.path.exists(local_path):
                try:
                    os.remove(local_path)
                except Exception:
                    pass
            shutil.rmtree(temp_dir, ignore_errors=True)

    @app.on_message(filters.text & ~filters.command([]))
    async def _text_flow_handler(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if await _is_banned(uid):
            return
        state = PENDING_CREATIONS.get(message.chat.id)
        if not state:
            return

        txt = (message.text or "").strip()
        if state.get("step") == "awaiting_title":
            state["title"] = txt[:120] or "Untitled Quiz"
            state["step"] = "awaiting_content"
            await message.reply_text(
                f"नाम <b>{state['title']}</b> तय हुआ।\n"
                "अब अपनी <code>.txt</code> फ़ाइल भेजें या प्रश्न टेक्स्ट में चिपकाएं।"
            )
            return

        if state.get("step") == "awaiting_content":
            questions = _parse_questions_from_text(txt)
            if not questions:
                await message.reply_text("प्रश्न सही फ़ॉर्मेट में नहीं मिले। कृपया `.txt` फ़ाइल भेजें या `/cancel` करें।")
                return
            PENDING_CREATIONS.pop(message.chat.id, None)
            title = state.get("title") or "Untitled Quiz"
            q_id = await _save_quiz_to_db(title, uid, questions)
            await message.reply_text(
                f"✅ <b>क्विज़ सेव हो गया!</b>\n"
                f"• नाम: <b>{title}</b>\n"
                f"• आईडी: <code>{q_id}</code>\n"
                f"• कुल प्रश्न: <b>{len(questions)}</b>"
            )

    @app.on_message(filters.command("quizzes"))
    async def _quizzes_cmd(_client: Client, message: Message) -> None:
        docs = await get_db().collection("quizzes").find({}).sort("_id", -1).limit(15).to_list(15)
        if not docs:
            await message.reply_text("कोई क्विज़ सेव नहीं है।")
            return
        lines = ["<b>सेव किए गए क्विज़:</b>"]
        for d in docs:
            q_len = len(d.get("questions") or d.get("items") or [])
            lines.append(f"• ID <code>{d.get('_id')}</code> — <b>{d.get('title') or d.get('name') or 'Untitled'}</b> ({q_len} प्रश्न)")
        await message.reply_text("\n".join(lines))

    @app.on_message(filters.command("deletequiz"))
    async def _deletequiz_cmd(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await _is_admin_or_owner(uid):
            await message.reply_text("केवल एडमिन या ओनर क्विज़ हटा सकते हैं।")
            return
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) < 2:
            await message.reply_text("उपयोग: <code>/deletequiz &lt;id&gt;</code>")
            return
        raw_id = parts[1].strip()
        target_id: Any = int(raw_id) if raw_id.isdigit() else raw_id
        res = await get_db().collection("quizzes").delete_one({"_id": target_id})
        if getattr(res, "deleted_count", 0):
            await message.reply_text(f"क्विज़ <code>{raw_id}</code> हटा दिया गया।")
        else:
            await message.reply_text("क्विज़ नहीं मिला।")

    @app.on_message(filters.command("startquiz"))
    async def _startquiz_cmd(client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if await _is_banned(uid):
            return
        chat_id = message.chat.id
        if chat_id in ACTIVE_RUNS:
            await message.reply_text("इस चैट में पहले से क्विज़ चल रहा है। रोकने के लिए <code>/stop</code> भेजें।")
            return
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) > 1:
            d = _parse_duration_seconds(parts[1])
            if d > 0:
                _get_chat_cfg(chat_id)["delay"] = max(3, min(30, d))
        asyncio.create_task(_execute_timed_quiz(client, chat_id))

    @app.on_message(filters.command("livequiz"))
    async def _livequiz_cmd(client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if await _is_banned(uid):
            return
        chat_id = message.chat.id
        if chat_id in ACTIVE_RUNS:
            await message.reply_text("इस चैट में पहले से क्विज़ चल रहा है। रोकने के लिए <code>/stop</code> भेजें।")
            return
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) > 1:
            d = _parse_duration_seconds(parts[1])
            if d > 0:
                _get_chat_cfg(chat_id)["delay"] = max(4, min(60, d))
        asyncio.create_task(_execute_live_poll_quiz(client, chat_id))

    @app.on_message(filters.command("time"))
    async def _time_cmd(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if await _is_banned(uid):
            return
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) < 2:
            curr = _get_chat_cfg(message.chat.id).get("auto_stop_sec", 0)
            await message.reply_text(
                f"वर्तमान ऑटो-स्टॉप समय: <b>{curr}s</b> (0 = बंद)\n"
                "सेट करने के लिए: <code>/time 5m</code> या <code>/time 120s</code>"
            )
            return
        sec = max(0, _parse_duration_seconds(parts[1]))
        _get_chat_cfg(message.chat.id)["auto_stop_sec"] = sec
        await message.reply_text(f"ऑटो-स्टॉप समय सेट हो गया: <b>{sec}s</b>।")

    @app.on_message(filters.command("schedule"))
    async def _schedule_cmd(client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if await _is_banned(uid):
            return
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) < 2:
            await message.reply_text("कितने समय बाद क्विज़ शुरू करना है? उदाहरण: <code>/schedule 2m</code> या <code>/schedule 30s</code>")
            return
        delay_sec = _parse_duration_seconds(parts[1])
        if delay_sec <= 0:
            await message.reply_text("सही समय लिखें, जैसे <code>/schedule 1m</code> या <code>/schedule 20s</code>।")
            return

        chat_id = message.chat.id
        old_task = SCHEDULED_TASKS.pop(chat_id, None)
        if old_task and not old_task.done():
            old_task.cancel()

        async def _delayed_start() -> None:
            try:
                await asyncio.sleep(delay_sec)
                if chat_id not in ACTIVE_RUNS:
                    await _execute_timed_quiz(client, chat_id)
            except asyncio.CancelledError:
                pass
            finally:
                SCHEDULED_TASKS.pop(chat_id, None)

        SCHEDULED_TASKS[chat_id] = asyncio.create_task(_delayed_start())
        await message.reply_text(f"क्विज़ <b>{delay_sec}s</b> बाद अपने-आप शुरू हो जाएगा।")

    @app.on_message(filters.command("pause"))
    async def _pause_cmd(_client: Client, message: Message) -> None:
        run = ACTIVE_RUNS.get(message.chat.id)
        if not run:
            await message.reply_text("अभी कोई क्विज़ नहीं चल रहा।")
            return
        run["paused"] = not run.get("paused", False)
        await message.reply_text("क्विज़ रोक दिया गया है।" if run["paused"] else "क्विज़ फिर से शुरू कर दिया गया है।")

    @app.on_message(filters.command("stop"))
    async def _stop_cmd(_client: Client, message: Message) -> None:
        sched = SCHEDULED_TASKS.pop(message.chat.id, None)
        if sched and not sched.done():
            sched.cancel()
        run = ACTIVE_RUNS.get(message.chat.id)
        if not run:
            await message.reply_text("अभी कोई क्विज़ नहीं चल रहा।")
            return
        run["stopped"] = True
        run["paused"] = False
        await message.reply_text("क्विज़ बंद किया जा रहा है...")

    @app.on_message(filters.command("myscore"))
    async def _myscore_cmd(_client: Client, message: Message) -> None:
        user = message.from_user
        if not user:
            return
        doc = await get_db().collection("users").find_one({"user_id": user.id}) or {}
        await message.reply_text(
            f"<b>आपका स्कोर कार्ड:</b>\n"
            f"• अंक: <b>{int(doc.get('score', 0))}</b>\n"
            f"• सही उत्तर: <b>{int(doc.get('correct_count', 0))}/{int(doc.get('total_attempts', 0))}</b>\n"
            f"• स्ट्रीक: <b>🔥 {int(doc.get('streak', 0))}</b>"
        )

    @app.on_message(filters.command("leaderboard"))
    async def _leaderboard_cmd(_client: Client, message: Message) -> None:
        docs = await get_db().collection("users").find({}).sort("score", -1).limit(10).to_list(10)
        ranked = [d for d in docs if int(d.get("score", 0)) > 0]
        if not ranked:
            await message.reply_text("अभी लीडरबोर्ड पर कोई स्कोर दर्ज नहीं है।")
            return
        medals = ["🥇", "🥈", "🥉"]
        lines = ["<b>टॉप स्कोरर्स:</b>"]
        for i, d in enumerate(ranked):
            prefix = medals[i] if i < 3 else f"<b>{i + 1}.</b>"
            name = d.get("first_name") or str(d.get("user_id"))
            lines.append(f"{prefix} {name} — <b>{int(d.get('score', 0))}</b> अंक")
        await message.reply_text("\n".join(lines))

    @app.on_message(filters.command("id"))
    async def _id_cmd(_client: Client, message: Message) -> None:
        u_id = message.from_user.id if message.from_user else 0
        c_id = message.chat.id if message.chat else 0
        await message.reply_text(f"• आपकी यूज़र आईडी: <code>{u_id}</code>\n• चैट आईडी: <code>{c_id}</code>")

    @app.on_message(filters.command("admin"))
    async def _admin_cmd(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if uid != _owner_id():
            await message.reply_text("केवल ओनर एडमिन बना सकते हैं।")
            return
        target_id = (
            message.reply_to_message.from_user.id
            if (message.reply_to_message and message.reply_to_message.from_user)
            else int((message.text or "").split(maxsplit=1)[1].strip())
            if len((message.text or "").split(maxsplit=1)) > 1 and (message.text or "").split(maxsplit=1)[1].strip().isdigit()
            else None
        )
        if not target_id:
            await message.reply_text("यूज़र के मैसेज को रिप्लाई करें या <code>/admin &lt;user_id&gt;</code> लिखें।")
            return
        await get_db().collection("users").update_one({"user_id": target_id}, {"$set": {"user_id": target_id, "is_admin": True}}, upsert=True)
        await message.reply_text(f"यूज़र <code>{target_id}</code> को एडमिन बना दिया गया।")

    @app.on_message(filters.command("removeadmin"))
    async def _removeadmin_cmd(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if uid != _owner_id():
            await message.reply_text("केवल ओनर एडमिन हटा सकते हैं।")
            return
        target_id = (
            message.reply_to_message.from_user.id
            if (message.reply_to_message and message.reply_to_message.from_user)
            else int((message.text or "").split(maxsplit=1)[1].strip())
            if len((message.text or "").split(maxsplit=1)) > 1 and (message.text or "").split(maxsplit=1)[1].strip().isdigit()
            else None
        )
        if not target_id:
            await message.reply_text("उपयोग: <code>/removeadmin &lt;user_id&gt;</code>")
            return
        await get_db().collection("users").update_one({"user_id": target_id}, {"$set": {"is_admin": False}}, upsert=True)
        await message.reply_text(f"यूज़र <code>{target_id}</code> का एडमिन पद हटा दिया गया।")

    @app.on_message(filters.command("ban"))
    async def _ban_cmd(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await _is_admin_or_owner(uid):
            await message.reply_text("केवल एडमिन या ओनर ब्लॉक कर सकते हैं।")
            return
        target_id = (
            message.reply_to_message.from_user.id
            if (message.reply_to_message and message.reply_to_message.from_user)
            else int((message.text or "").split(maxsplit=1)[1].strip())
            if len((message.text or "").split(maxsplit=1)) > 1 and (message.text or "").split(maxsplit=1)[1].strip().isdigit()
            else None
        )
        if not target_id or target_id == _owner_id():
            await message.reply_text("सही यूज़र को रिप्लाई करें या <code>/ban &lt;user_id&gt;</code> लिखें।")
            return
        await get_db().collection("users").update_one({"user_id": target_id}, {"$set": {"user_id": target_id, "is_banned": True}}, upsert=True)
        await message.reply_text(f"यूज़र <code>{target_id}</code> को ब्लॉक कर दिया गया।")

    @app.on_message(filters.command("save"))
    async def _save_cmd(_client: Client, message: Message) -> None:
        parts = (message.text or "").split(maxsplit=1)
        folder_name = parts[1].strip() if len(parts) > 1 else "General"
        latest = await _get_latest_quiz()
        if not latest:
            await message.reply_text("सेव करने के लिए कोई क्विज़ नहीं मिला।")
            return
        folders = _get_chat_cfg(message.chat.id)["saved_folders"]
        lst = folders.setdefault(folder_name, [])
        if latest["id"] not in lst:
            lst.append(latest["id"])
        await message.reply_text(f"क्विज़ <b>{latest['title']}</b> फ़ोल्डर <b>{folder_name}</b> में सेव हो गया।")

    @app.on_message(filters.command("restart"))
    async def _restart_cmd(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await _is_admin_or_owner(uid):
            await message.reply_text("केवल एडमिन या ओनर रीस्टार्ट कर सकते हैं।")
            return
        await message.reply_text("बॉट रीस्टार्ट हो रहा है...")
        try:
            await close_db()
        except Exception:
            pass
        await asyncio.sleep(0.5)
        os.execv(sys.executable, [sys.executable] + sys.argv)

    @app.on_message(filters.command("help"))
    async def _help_cmd(_client: Client, message: Message) -> None:
        await message.reply_text(
            "<b>संस्कारी ज्ञानशाला क्विज़ — कमांड्स:</b>\n"
            "• <code>/start</code> | <code>/help</code>\n"
            "• <code>/create</code> | <code>/cancel</code> | <code>/quizzes</code> | <code>/deletequiz &lt;id&gt;</code>\n"
            "• <code>/startquiz [delay]</code> — पार्टी पॉपअप + बिना ऑटो-सिलेक्ट के\n"
            "• <code>/livequiz [delay]</code> — लाइव पोल क्विज़\n"
            "• <code>/time &lt;sec/min&gt;</code> — ऑटो-स्टॉप समय\n"
            "• <code>/schedule &lt;sec/min&gt;</code> — ऑटो-स्टार्ट समय\n"
            "• <code>/pause</code> | <code>/stop</code>\n"
            "• <code>/myscore</code> | <code>/leaderboard</code>\n"
            "• <code>/id</code> | <code>/admin</code> | <code>/removeadmin</code> | <code>/ban</code> | <code>/save</code> | <code>/restart</code>"
        )

    return app


async def run_bot() -> None:
    app = build_single_bot_client()
    await app.start()
    me = await app.get_me()
    logger.info("Single bot started as @%s", me.username)
    try:
        await idle()
    finally:
        if app.is_initialized:
            await app.stop()


main = run_bot