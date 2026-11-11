"""
StudyBuddy bot – AI riêng cho từng kênh nhóm học.

Lệnh:
  /ask <câu hỏi>        Hỏi AI của nhóm (hoặc tag @StudyBuddy trong kênh nhóm)
  /ai-setup ...         Cập nhật hồ sơ nhóm để AI hiểu nhóm (môn, mục tiêu, lịch, ngôn ngữ, ghi chú)
  /ai-profile           Xem AI đang biết gì về nhóm
  /ai-reset             Xoá bộ nhớ hội thoại của nhóm (Mod/Admin)
  /group-create <level> Tạo nhóm thử G-xxx (Admin) – thay cho /match khi chưa có
  /group-add <member>   Thêm người vào nhóm hiện tại (Admin/Mod)
"""
import asyncio
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

import discord
from discord import app_commands
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

import db

load_dotenv(Path(__file__).with_name(".env"))
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0"))
MODEL = os.getenv("AI_MODEL", "gemini-3.8-flash")
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "20"))
MEMORY_TURNS = 20          # số tin gần nhất AI nhớ trong mỗi nhóm
GROUP_CATEGORIES = {"👥 HIGH SCHOOL GROUPS": "High School", "👥 UNIVERSITY GROUPS": "University"}
LOG_CHANNEL_NAME = "bot-logs"

# ───────────────────────── logging ─────────────────────────
# Ghi ra màn hình + file logs/bot.log (tối đa 5 file x 2 MB, tự xoay vòng).
# Cảnh báo/lỗi của bot còn được gửi vào kênh #bot-logs (xem DiscordAlertHandler).
LOG_DIR = Path(__file__).with_name("logs")
LOG_DIR.mkdir(exist_ok=True)
_fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
_file = RotatingFileHandler(LOG_DIR / "bot.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
_console = logging.StreamHandler()
for h in (_file, _console):
    h.setFormatter(_fmt)
logging.basicConfig(level=logging.INFO, handlers=[_file, _console])
log = logging.getLogger("studybuddy")

ai = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
GUILD = discord.Object(id=GUILD_ID)


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self.log_channel: discord.TextChannel | None = None

    async def setup_hook(self):
        self.tree.copy_global_to(guild=GUILD)
        await self.tree.sync(guild=GUILD)

    async def on_error(self, event_method, *args, **kwargs):
        log.exception("Lỗi trong sự kiện %s", event_method)


bot = Bot()


class DiscordAlertHandler(logging.Handler):
    """Gửi cảnh báo/lỗi của logger 'studybuddy' vào #bot-logs để bạn thấy ngay trên Discord."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.setFormatter(_fmt)

    def emit(self, record):
        channel = bot.log_channel
        if channel is None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        text = self.format(record)[-1800:]
        icon = "🔴" if record.levelno >= logging.ERROR else "🟡"
        loop.create_task(self._send(channel, f"{icon} ```\n{text}\n```"))

    @staticmethod
    async def _send(channel, text):
        try:
            await channel.send(text)
        except Exception:  # không ghi log ở đây để tránh vòng lặp lỗi
            pass


log.addHandler(DiscordAlertHandler())


# ───────────────────────── helpers ─────────────────────────
def is_staff(member: discord.Member) -> bool:
    return member.guild_permissions.administrator or any(r.name == "Moderator" for r in member.roles)


def system_prompt(g: dict) -> str:
    return f"""You are StudyBuddy, the private AI study assistant of study group "{g['name']}" on a Discord server.
Level: {g['level'] or 'University'}. Subject: {g['subject'] or 'not set'}. Group goal: {g['goal'] or 'not set'}.
Study schedule: {g['schedule'] or 'not set'}. Extra notes from the group: {g['notes'] or 'none'}.

How to help:
- Reply in {g['language']} unless the student writes in another language.
- Teach, don't do homework: give hints and guiding questions first; show a full solution only if the student
  has shown their own attempt or explicitly asks after trying.
- Keep answers short and Discord-friendly (under ~250 words). Use LaTeX-free math (plain text like x^2) and
  code blocks for code.
- Use what you remember from this group's earlier conversation to keep continuity and track progress.
- Some members may be under 18: keep content age-appropriate, never ask for personal information,
  and never suggest moving the conversation to private messages."""


def split(text: str, size: int = 1900) -> list[str]:
    return [text[i:i + size] for i in range(0, len(text), size)] or ["(trống)"]


NOT_GROUP = "Lệnh này chỉ dùng trong kênh nhóm học."


async def ask_ai(g: dict, user: discord.abc.User, question: str) -> list[str]:
    left = db.quota_left(user.id, DAILY_LIMIT)
    if left <= 0:
        return [f"⏳ Bạn đã dùng hết {DAILY_LIMIT} lượt hỏi AI hôm nay. Quay lại vào ngày mai nhé!"]

    history = db.recent_memory(g["id"], MEMORY_TURNS)
    content = f"[{user.display_name}]: {question}"
    contents = [types.Content(role="model" if m["role"] == "assistant" else "user",
                              parts=[types.Part(text=m["content"])])
                for m in history + [{"role": "user", "content": content}]]
    try:
        resp = await ai.aio.models.generate_content(
            model=MODEL, contents=contents,
            config=types.GenerateContentConfig(system_instruction=system_prompt(g), max_output_tokens=1500),
        )
        answer = (resp.text or "").strip()
    except errors.APIError as e:
        code = getattr(e, "code", None)
        log.warning("Gemini lỗi %s ở nhóm %s: %s", code, g["name"], e)
        if code == 429:
            return ["⏳ AI đang hết lượt miễn phí (giới hạn của Google). Thử lại sau ít phút nhé. Lượt của bạn không bị trừ."]
        return ["⚠️ AI đang gặp sự cố, thử lại sau ít phút. Lượt của bạn không bị trừ."]
    except Exception:
        log.exception("Lỗi không xác định khi gọi AI ở nhóm %s", g["name"])
        return ["⚠️ AI đang gặp sự cố, thử lại sau ít phút. Lượt của bạn không bị trừ."]

    if not answer:
        return ["🤔 Mình chưa trả lời được câu này, bạn hỏi lại theo cách khác nhé. Lượt của bạn không bị trừ."]

    # Chỉ trừ lượt và lưu bộ nhớ khi AI đã trả lời thành công.
    db.consume_quota(user.id)
    db.upsert_user(user.id, user.display_name)
    db.add_memory(g["id"], "user", content)
    db.add_memory(g["id"], "assistant", answer)
    db.log_event("ai_question", user.id, g["id"], chars=len(question))
    return split(answer + f"\n-# Còn {left - 1} lượt hỏi hôm nay")


# ───────────────────────── AI commands ─────────────────────────
@bot.tree.command(name="ask", description="Hỏi AI riêng của nhóm bạn")
@app_commands.describe(question="Câu hỏi của bạn")
async def ask(inter: discord.Interaction, question: str):
    g = db.group_by_channel(inter.channel_id)
    if not g:
        return await inter.response.send_message(NOT_GROUP, ephemeral=True)
    await inter.response.defer(thinking=True)
    parts = await ask_ai(g, inter.user, question)
    await inter.followup.send(f"**❓ {inter.user.display_name}:** {question[:300]}\n\n{parts[0]}")
    for p in parts[1:]:
        await inter.followup.send(p)


@bot.event
async def on_message(msg: discord.Message):
    # Tag @StudyBuddy trong kênh nhóm = hỏi AI (không cần Message Content intent vì bot được tag)
    if msg.author.bot or bot.user not in msg.mentions:
        return
    g = db.group_by_channel(msg.channel.id)
    if not g:
        return
    question = msg.content.replace(f"<@{bot.user.id}>", "").replace(f"<@!{bot.user.id}>", "").strip()
    if not question:
        return await msg.reply("Bạn muốn hỏi gì? Ví dụ: `@StudyBuddy giải thích đạo hàm là gì`")
    async with msg.channel.typing():
        parts = await ask_ai(g, msg.author, question)
    await msg.reply(parts[0])
    for p in parts[1:]:
        await msg.channel.send(p)


@bot.tree.command(name="ai-setup", description="Cập nhật hồ sơ nhóm để AI hiểu nhóm hơn")
@app_commands.describe(subject="Môn học chính", goal="Mục tiêu của nhóm", schedule="Lịch học",
                       language="Ngôn ngữ AI trả lời", notes="Ghi chú thêm (trình độ, điểm yếu…)")
@app_commands.choices(language=[app_commands.Choice(name=n, value=n) for n in ("English", "Vietnamese")])
async def ai_setup(inter: discord.Interaction, subject: str = None, goal: str = None, schedule: str = None,
                   language: app_commands.Choice[str] = None, notes: str = None):
    g = db.group_by_channel(inter.channel_id)
    if not g:
        return await inter.response.send_message(NOT_GROUP, ephemeral=True)
    db.update_group(g["id"], subject=subject, goal=goal, schedule=schedule,
                    language=language.value if language else None, notes=notes)
    db.log_event("group_profile_updated", inter.user.id, g["id"])
    await inter.response.send_message(embed=profile_embed(db.get_group(g["id"])))


@bot.tree.command(name="ai-profile", description="Xem AI đang biết gì về nhóm")
async def ai_profile(inter: discord.Interaction):
    g = db.group_by_channel(inter.channel_id)
    if not g:
        return await inter.response.send_message(NOT_GROUP, ephemeral=True)
    await inter.response.send_message(embed=profile_embed(g), ephemeral=True)


def profile_embed(g: dict) -> discord.Embed:
    e = discord.Embed(title=f"🤖 AI của nhóm {g['name']}", colour=discord.Colour.blurple())
    for key, label in (("subject", "Môn"), ("goal", "Mục tiêu"), ("schedule", "Lịch học"),
                       ("language", "Ngôn ngữ"), ("notes", "Ghi chú")):
        e.add_field(name=label, value=g[key] or "—", inline=key not in ("goal", "notes"))
    e.set_footer(text=f"AI nhớ {MEMORY_TURNS} tin gần nhất của nhóm • /ai-setup để sửa")
    return e


@bot.tree.command(name="ai-reset", description="Xoá bộ nhớ hội thoại AI của nhóm (Mod/Admin)")
async def ai_reset(inter: discord.Interaction):
    if not is_staff(inter.user):
        return await inter.response.send_message("Chỉ Mod/Admin dùng được lệnh này.", ephemeral=True)
    g = db.group_by_channel(inter.channel_id)
    if not g:
        return await inter.response.send_message(NOT_GROUP, ephemeral=True)
    db.clear_memory(g["id"])
    db.log_event("ai_memory_reset", inter.user.id, g["id"])
    await inter.response.send_message("🧹 Đã xoá bộ nhớ hội thoại của AI trong nhóm này.")


# ───────────────────────── group management (tạm thời) ─────────────────────────
@bot.tree.command(name="group-create", description="Tạo nhóm học thử (Admin)")
@app_commands.choices(level=[app_commands.Choice(name=v, value=k) for k, v in GROUP_CATEGORIES.items()])
async def group_create(inter: discord.Interaction, level: app_commands.Choice[str]):
    if not inter.user.guild_permissions.administrator:
        return await inter.response.send_message("Chỉ Admin dùng được lệnh này.", ephemeral=True)
    await inter.response.defer(ephemeral=True, thinking=True)  # tạo kênh mất >3s
    guild = inter.guild
    cat = discord.utils.get(guild.categories, name=level.value)
    if cat is None:
        log.warning("Không tìm thấy category %s – kênh nhóm sẽ nằm ngoài category", level.value)

    grp = db.reserve_group(GROUP_CATEGORIES[level.value], inter.user.id)
    slug = grp["name"].replace("-", "").lower()  # G-003 -> g003
    role = chat = voice = None
    try:
        role = await guild.create_role(name=grp["name"], mentionable=False)
        ow = {guild.default_role: discord.PermissionOverwrite(view_channel=False),
              role: discord.PermissionOverwrite(view_channel=True, send_messages=True, connect=True, speak=True),
              # bot phải tự thấy kênh, nếu không sẽ không gửi được lời chào / trả lời AI
              guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, embed_links=True,
                                                    connect=True, manage_channels=True)}
        mod = discord.utils.get(guild.roles, name="Moderator")
        if mod:
            ow[mod] = discord.PermissionOverwrite(view_channel=True)
        chat = await guild.create_text_channel(f"{slug}-chat", category=cat, overwrites=ow)
        voice = await guild.create_voice_channel(f"{slug}-room", category=cat, overwrites=ow, user_limit=6)
        db.activate_group(grp["id"], chat.id, voice.id, role.id)
    except discord.HTTPException:
        db.set_group_status(grp["id"], "failed")
        log.exception("Tạo nhóm %s thất bại", grp["name"])
        # Dọn những gì đã kịp tạo để không để lại role/kênh mồ côi.
        for obj in (voice, chat, role):
            if obj is not None:
                try:
                    await obj.delete(reason="Tạo nhóm thất bại")
                except discord.HTTPException:
                    log.warning("Không xoá được %s sau khi tạo nhóm thất bại", obj)
        return await inter.followup.send(
            "⚠️ Không tạo được nhóm. Bot cần các quyền: Manage Roles, Manage Channels, View Channels, "
            "Send Messages, Connect, Speak.", ephemeral=True)

    db.add_member(grp["id"], inter.user.id, inter.user.display_name, role="leader")
    await inter.user.add_roles(role)
    db.log_event("group_created", inter.user.id, grp["id"], level=GROUP_CATEGORIES[level.value])
    log.info("Đã tạo nhóm %s (id %s) bởi %s", grp["name"], grp["id"], inter.user)
    await chat.send(f"👋 Chào nhóm **{grp['name']}**! Dùng `/ai-setup` để cho AI biết môn, mục tiêu và lịch học của nhóm, "
                    f"rồi hỏi bằng `/ask` hoặc tag {bot.user.mention}.")
    await inter.followup.send(f"✅ Đã tạo {role.mention} → {chat.mention}", ephemeral=True)


@bot.tree.command(name="group-add", description="Thêm thành viên vào nhóm của kênh này (Admin/Mod)")
async def group_add(inter: discord.Interaction, member: discord.Member):
    g = db.group_by_channel(inter.channel_id)
    if not is_staff(inter.user) or not g:
        return await inter.response.send_message("Chỉ Mod/Admin, và chỉ trong kênh nhóm.", ephemeral=True)
    role = inter.guild.get_role(g["role_id"]) if g["role_id"] else None
    if not role:
        log.warning("Nhóm %s không có role hợp lệ (role_id=%s)", g["name"], g["role_id"])
        return await inter.response.send_message("Không tìm thấy role của nhóm.", ephemeral=True)
    added = db.add_member(g["id"], member.id, member.display_name)
    await member.add_roles(role)
    if not added:
        return await inter.response.send_message(f"{member.mention} đã ở trong {role.mention} rồi.", ephemeral=True)
    db.log_event("member_added", member.id, g["id"], by=inter.user.id)
    await inter.response.send_message(f"✅ Đã thêm {member.mention} vào {role.mention}")


# ───────────────────────── lỗi & khởi động ─────────────────────────
@bot.tree.error
async def on_app_command_error(inter: discord.Interaction, error: app_commands.AppCommandError):
    name = inter.command.name if inter.command else "?"
    log.error("Lỗi lệnh /%s của %s", name, inter.user, exc_info=error)
    msg = "⚠️ Có lỗi xảy ra, admin đã được báo. Thử lại sau nhé."
    try:
        if inter.response.is_done():
            await inter.followup.send(msg, ephemeral=True)
        else:
            await inter.response.send_message(msg, ephemeral=True)
    except discord.HTTPException:
        pass


def archive_deleted_groups(guild: discord.Guild) -> None:
    """Nhóm có kênh chat đã bị xoá trên Discord → chuyển sang 'archived' (giữ lại số liệu)."""
    for g in db.active_groups():
        if g["channel_id"] and guild.get_channel(g["channel_id"]) is None:
            db.set_group_status(g["id"], "archived")
            db.log_event("group_archived", None, g["id"], reason="channel_deleted")
            log.info("Nhóm %s: kênh đã bị xoá → đã lưu trữ", g["name"])


def backfill_old_groups(guild: discord.Guild) -> None:
    """Nhóm từ database cũ chỉ có channel_id: bổ sung level, role, phòng voice một lần."""
    for g in db.groups_missing_discord_info():
        chat = guild.get_channel(g["channel_id"]) if g["channel_id"] else None
        if chat is None:
            db.set_group_status(g["id"], "archived")
            log.warning("Nhóm %s: kênh không còn tồn tại → đã lưu trữ", g["name"])
            continue
        level = GROUP_CATEGORIES.get(chat.category.name) if chat.category else None
        role = discord.utils.get(guild.roles, name=g["name"])
        voice = discord.utils.get(guild.voice_channels, name=chat.name.replace("-chat", "-room"))
        db.set_group_discord_info(g["id"], level=level or "University",
                                  role_id=role.id if role else None, voice_channel_id=voice.id if voice else None)
        log.info("Đã bổ sung thông tin cho nhóm %s (role=%s, voice=%s)", g["name"], bool(role), bool(voice))


@bot.event
async def on_ready():
    guild = bot.get_guild(GUILD_ID)
    if guild is None:
        log.error("Bot không ở trong server GUILD_ID=%s", GUILD_ID)
        return
    bot.log_channel = discord.utils.get(guild.text_channels, name=LOG_CHANNEL_NAME)
    if bot.log_channel is None:
        log.warning("Không tìm thấy kênh #%s – cảnh báo chỉ ghi vào file log", LOG_CHANNEL_NAME)
    archive_deleted_groups(guild)
    backfill_old_groups(guild)
    log.info("✅ %s online – model %s, %s lượt/người/ngày", bot.user, MODEL, DAILY_LIMIT)


if __name__ == "__main__":
    if not (TOKEN and GUILD_ID and os.getenv("GEMINI_API_KEY")):
        raise SystemExit("Thiếu DISCORD_TOKEN, GUILD_ID hoặc GEMINI_API_KEY trong .env")
    bot.run(TOKEN, log_handler=None)  # dùng cấu hình logging ở trên
