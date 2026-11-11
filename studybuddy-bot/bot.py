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
import os

import discord
from discord import app_commands
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

import db

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0"))
MODEL = os.getenv("AI_MODEL", "gemini-3.8-flash")
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "20"))
MEMORY_TURNS = 20          # số tin gần nhất AI nhớ trong mỗi nhóm
GROUP_CATEGORIES = {"👥 HIGH SCHOOL GROUPS": "High School", "👥 UNIVERSITY GROUPS": "University"}

ai = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
GUILD = discord.Object(id=GUILD_ID)


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        self.tree.copy_global_to(guild=GUILD)
        await self.tree.sync(guild=GUILD)


bot = Bot()


# ───────────────────────── helpers ─────────────────────────
def group_level(channel) -> str | None:
    """Trả về 'High School'/'University' nếu kênh nằm trong category nhóm, ngược lại None."""
    cat = getattr(channel, "category", None)
    return GROUP_CATEGORIES.get(cat.name) if cat else None


def is_staff(member: discord.Member) -> bool:
    return member.guild_permissions.administrator or any(r.name == "Moderator" for r in member.roles)


def system_prompt(g: dict, level: str) -> str:
    return f"""You are StudyBuddy, the private AI study assistant of study group "{g['name']}" on a Discord server.
Level: {level}. Subject: {g['subject'] or 'not set'}. Group goal: {g['goal'] or 'not set'}.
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


async def ask_ai(channel, user: discord.abc.User, question: str) -> list[str]:
    level = group_level(channel)
    g = db.get_group(channel.id, default_name=channel.name.replace("-chat", "").upper())
    remaining = db.use_quota(user.id, DAILY_LIMIT)
    if remaining is None:
        return [f"⏳ Bạn đã dùng hết {DAILY_LIMIT} lượt hỏi AI hôm nay. Quay lại vào ngày mai nhé!"]

    history = db.recent_memory(channel.id, MEMORY_TURNS)
    content = f"[{user.display_name}]: {question}"
    contents = [types.Content(role="model" if m["role"] == "assistant" else "user",
                              parts=[types.Part(text=m["content"])])
                for m in history + [{"role": "user", "content": content}]]
    try:
        resp = await ai.aio.models.generate_content(
            model=MODEL, contents=contents,
            config=types.GenerateContentConfig(system_instruction=system_prompt(g, level),
                                               max_output_tokens=1500),
        )
        answer = (resp.text or "").strip() or "🤔 Mình chưa trả lời được câu này, bạn hỏi lại theo cách khác nhé."
    except errors.APIError as e:
        print("AI error:", e)
        if getattr(e, "code", None) == 429:
            return ["⏳ AI đang hết lượt miễn phí (giới hạn của Google). Thử lại sau ít phút nhé."]
        return ["⚠️ AI đang gặp sự cố, thử lại sau ít phút."]

    db.add_memory(channel.id, "user", content)
    db.add_memory(channel.id, "assistant", answer)
    return split(answer + f"\n-# Còn {remaining} lượt hỏi hôm nay")


# ───────────────────────── AI commands ─────────────────────────
@bot.tree.command(name="ask", description="Hỏi AI riêng của nhóm bạn")
@app_commands.describe(question="Câu hỏi của bạn")
async def ask(inter: discord.Interaction, question: str):
    if not group_level(inter.channel):
        return await inter.response.send_message("Lệnh này chỉ dùng trong kênh nhóm học.", ephemeral=True)
    await inter.response.defer(thinking=True)
    parts = await ask_ai(inter.channel, inter.user, question)
    await inter.followup.send(f"**❓ {inter.user.display_name}:** {question[:300]}\n\n{parts[0]}")
    for p in parts[1:]:
        await inter.followup.send(p)


@bot.event
async def on_message(msg: discord.Message):
    # Tag @StudyBuddy trong kênh nhóm = hỏi AI (không cần Message Content intent vì bot được tag)
    if msg.author.bot or bot.user not in msg.mentions or not group_level(msg.channel):
        return
    question = msg.content.replace(f"<@{bot.user.id}>", "").strip()
    if not question:
        return await msg.reply("Bạn muốn hỏi gì? Ví dụ: `@StudyBuddy giải thích đạo hàm là gì`")
    async with msg.channel.typing():
        parts = await ask_ai(msg.channel, msg.author, question)
    await msg.reply(parts[0])
    for p in parts[1:]:
        await msg.channel.send(p)


@bot.tree.command(name="ai-setup", description="Cập nhật hồ sơ nhóm để AI hiểu nhóm hơn")
@app_commands.describe(subject="Môn học chính", goal="Mục tiêu của nhóm", schedule="Lịch học",
                       language="Ngôn ngữ AI trả lời", notes="Ghi chú thêm (trình độ, điểm yếu…)")
@app_commands.choices(language=[app_commands.Choice(name=n, value=n) for n in ("English", "Vietnamese")])
async def ai_setup(inter: discord.Interaction, subject: str = None, goal: str = None, schedule: str = None,
                   language: app_commands.Choice[str] = None, notes: str = None):
    if not group_level(inter.channel):
        return await inter.response.send_message("Lệnh này chỉ dùng trong kênh nhóm học.", ephemeral=True)
    db.get_group(inter.channel.id, default_name=inter.channel.name.replace("-chat", "").upper())
    db.update_group(inter.channel.id, subject=subject, goal=goal, schedule=schedule,
                    language=language.value if language else None, notes=notes)
    await inter.response.send_message(embed=profile_embed(inter.channel))


@bot.tree.command(name="ai-profile", description="Xem AI đang biết gì về nhóm")
async def ai_profile(inter: discord.Interaction):
    if not group_level(inter.channel):
        return await inter.response.send_message("Lệnh này chỉ dùng trong kênh nhóm học.", ephemeral=True)
    await inter.response.send_message(embed=profile_embed(inter.channel), ephemeral=True)


def profile_embed(channel) -> discord.Embed:
    g = db.get_group(channel.id, default_name=channel.name.replace("-chat", "").upper())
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
    db.clear_memory(inter.channel.id)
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
    n = 1
    while discord.utils.get(guild.roles, name=f"G-{n:03d}"):
        n += 1
    name = f"G-{n:03d}"
    role = await guild.create_role(name=name, mentionable=False)
    mod = discord.utils.get(guild.roles, name="Moderator")
    ow = {guild.default_role: discord.PermissionOverwrite(view_channel=False),
          role: discord.PermissionOverwrite(view_channel=True, send_messages=True, connect=True, speak=True)}
    if mod:
        ow[mod] = discord.PermissionOverwrite(view_channel=True)
    chat = await guild.create_text_channel(f"g{n:03d}-chat", category=cat, overwrites=ow)
    await guild.create_voice_channel(f"g{n:03d}-room", category=cat, overwrites=ow, user_limit=6)
    db.get_group(chat.id, default_name=name)
    await inter.user.add_roles(role)
    await chat.send(f"👋 Chào nhóm **{name}**! Dùng `/ai-setup` để cho AI biết môn, mục tiêu và lịch học của nhóm, "
                    f"rồi hỏi bằng `/ask` hoặc tag {bot.user.mention}.")
    await inter.followup.send(f"✅ Đã tạo {role.mention} → {chat.mention}", ephemeral=True)


@bot.tree.command(name="group-add", description="Thêm thành viên vào nhóm của kênh này (Admin/Mod)")
async def group_add(inter: discord.Interaction, member: discord.Member):
    if not is_staff(inter.user) or not group_level(inter.channel):
        return await inter.response.send_message("Chỉ Mod/Admin, và chỉ trong kênh nhóm.", ephemeral=True)
    role = discord.utils.get(inter.guild.roles, name=inter.channel.name.split("-")[0].replace("g", "G-", 1))
    if not role:
        return await inter.response.send_message("Không tìm thấy role của nhóm.", ephemeral=True)
    await member.add_roles(role)
    await inter.response.send_message(f"✅ Đã thêm {member.mention} vào {role.mention}")


@bot.event
async def on_ready():
    print(f"✅ {bot.user} online – model {MODEL}, {DAILY_LIMIT} lượt/người/ngày")


if __name__ == "__main__":
    if not (TOKEN and GUILD_ID and os.getenv("GEMINI_API_KEY")):
        raise SystemExit("Thiếu DISCORD_TOKEN, GUILD_ID hoặc GEMINI_API_KEY trong .env")
    bot.run(TOKEN)
