"""
StudyBuddy – dựng server Discord tự động.

Cách chạy:  python setup_server.py
Cần file .env có DISCORD_TOKEN và GUILD_ID (xem .env).
Chạy lại nhiều lần được: role/kênh nào đã có (trùng tên) sẽ được bỏ qua.
"""
import asyncio
import os

import discord
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0"))

P = discord.PermissionOverwrite
C = discord.Colour

# ───────────────────────── ROLES (từ cao xuống thấp) ─────────────────────────
TIMEZONES = ["UTC+9", "UTC+8", "UTC+7", "UTC+1", "UTC+0", "UTC-5", "UTC-8"]
ROLES = [
    ("Admin", C.red(), discord.Permissions(administrator=True), True),
    ("Moderator", C.orange(), discord.Permissions(
        moderate_members=True, manage_messages=True, manage_threads=True,
        mute_members=True, move_members=True, view_audit_log=True), True),
    ("Mentor", C.purple(), discord.Permissions.none(), True),
    ("Premium", C.gold(), discord.Permissions.none(), True),
    ("High School", C.light_grey(), discord.Permissions.none(), False),
    ("University", C.light_grey(), discord.Permissions.none(), False),
    ("Math", C.default(), discord.Permissions.none(), False),
    ("Physics", C.default(), discord.Permissions.none(), False),
    ("CS", C.default(), discord.Permissions.none(), False),
    ("English", C.default(), discord.Permissions.none(), False),
    *[(tz, C.default(), discord.Permissions.none(), False) for tz in TIMEZONES],
    ("EN", C.default(), discord.Permissions.none(), False),
    ("VI", C.default(), discord.Permissions.none(), False),
    ("Member", C.from_rgb(185, 187, 190), discord.Permissions.none(), False),
]

WELCOME = """# 👋 Welcome to StudyBuddy!
StudyBuddy matches you with a small study group (4–5 people) that fits your level, subjects and time zone.

**Get started in 3 steps**
① Read <#{rules}>
② Pick your roles (onboarding)
③ Go to <#{bot}> and type `/profile`, then `/match`

*Chào mừng bạn đến StudyBuddy! Đọc luật → chọn role → gõ `/profile` rồi `/match`.*"""

RULES = """# 📜 Server Rules / Nội quy
**1. Be respectful.** No harassment, hate speech or insults. — *Tôn trọng mọi người.*
**2. No spam or ads.** No self-promotion or unsolicited links. — *Không spam, quảng cáo.*
**3. No cheating.** Don't share live exam answers or do others' graded work. — *Không gian lận thi cử.*
**4. Protect privacy.** Don't ask for or share personal info (phone, address, ID). — *Không xin/chia sẻ thông tin cá nhân.*
**5. No unwanted DMs.** Keep study talk in your group channels. — *Không DM làm phiền.*
**6. Keep it safe for all ages.** — *Nội dung phù hợp mọi lứa tuổi.*
**7. Adults must not privately contact members under 18.** — *Nghiêm cấm người lớn liên hệ riêng với học sinh dưới 18.*
**8. Use English in public channels** (Vietnamese in #vietnamese). — *Dùng tiếng Anh ở kênh chung.*
**9. Report problems with `/report`.** — *Gặp vi phạm hãy dùng `/report`.*

**Consequences / Hình thức xử lý:** warning → mute → ban."""

# Overwrite presets
HIDE = P(view_channel=False)
SEE_SEND = P(view_channel=True, send_messages=True, connect=True, speak=True)
READ_ONLY = P(view_channel=True, send_messages=False, create_public_threads=False,
              create_private_threads=False, add_reactions=True)
MOD = P(view_channel=True, send_messages=True, connect=True)


def tags(*names, moderated=()):
    return [discord.ForumTag(name=n, moderated=n in moderated) for n in names]


async def build(guild: discord.Guild):
    log = lambda m: print("  " + m)
    ev = guild.default_role

    # ── 1. Roles ──
    print("[1/5] Roles")
    R = {}
    for name, colour, perms, hoist in ROLES:
        role = discord.utils.get(guild.roles, name=name)
        if role is None:
            role = await guild.create_role(name=name, colour=colour, permissions=perms,
                                           hoist=hoist, mentionable=False)
            log(f"+ @{name}")
        R[name] = role

    def base(everyone, member, extra=None):
        ow = {ev: everyone, R["Member"]: member, R["Moderator"]: MOD}
        ow.update(extra or {})
        return ow

    # ── 2. Categories & channels ──
    # kind: text | news | forum | voice ; per-channel "ow" overrides category overwrites
    LAYOUT = [
        ("📌 START HERE", base(READ_ONLY, READ_ONLY), [
            ("text", "welcome", {}),
            ("text", "rules", {}),
            ("text", "server-guide", {}),
            ("news", "announcements", {}),
        ]),
        ("🛡 STAFF", base(HIDE, HIDE), [
            ("text", "mod-chat", {}),
            ("text", "reports", {}),
            ("text", "bot-logs", {}),
            ("text", "audit", {}),
        ]),
        ("🤖 STUDYBUDDY", base(HIDE, SEE_SEND), [
            ("text", "start-here-bot", {"slowmode_delay": 30,
                                        "topic": "Chỉ dùng /profile và /match. Bot trả lời riêng cho bạn."}),
            ("text", "bot-commands", {"topic": "/stats, /schedule, /leave …"}),
            ("text", "ask-ai", {"topic": "/ask, /check, /quiz – bot trả lời trong thread.",
                                "ow": {R["Member"]: P(view_channel=True, send_messages=True,
                                                     create_public_threads=False,
                                                     send_messages_in_threads=True)}}),
        ]),
        ("💬 COMMUNITY", base(HIDE, SEE_SEND), [
            ("text", "general", {}),
            ("forum", "introductions", {"topic": "Tên · Nước · Đang học gì · Mục tiêu 3 tháng"}),
            ("forum", "study-tips", {"available_tags": tags("Focus", "Note-taking", "Exam", "Tools")}),
            ("text", "wins", {}),
            ("text", "off-topic", {}),
            ("text", "vietnamese", {"ow": {R["Member"]: HIDE, R["VI"]: SEE_SEND}}),
        ]),
        ("🎯 ACCOUNTABILITY", base(HIDE, SEE_SEND), [
            ("text", "daily-goals", {"topic": "Gõ /goal đầu ngày."}),
            ("text", "study-log", {"ow": {R["Member"]: READ_ONLY}}),
            ("text", "leaderboard", {"ow": {R["Member"]: READ_ONLY}}),
        ]),
        ("📚 SUBJECTS", base(HIDE, HIDE), [
            ("forum", "math", {"available_tags": tags("Algebra", "Calculus", "Linear Algebra", "Statistics", "Solved"),
                               "ow": {R["Math"]: SEE_SEND}}),
            ("forum", "physics", {"available_tags": tags("Mechanics", "E&M", "Waves", "Thermo", "Solved"),
                                  "ow": {R["Physics"]: SEE_SEND}}),
            ("forum", "computer-science", {"available_tags": tags("Python", "C/C++", "DSA", "Web", "Solved"),
                                           "topic": "Bắt buộc dùng code block cho code.",
                                           "ow": {R["CS"]: SEE_SEND}}),
            ("forum", "english", {"available_tags": tags("IELTS", "SAT", "Writing", "Speaking", "Solved"),
                                  "ow": {R["English"]: SEE_SEND}}),
            ("forum", "exams", {"available_tags": tags("SAT", "IB", "A-Level", "THPT", "University"),
                                "ow": {R["Member"]: SEE_SEND}}),
        ]),
        ("🔊 OPEN STUDY ROOMS", base(HIDE, SEE_SEND), [
            ("voice", "silent-study", {"user_limit": 25,
                                       "ow": {R["Member"]: P(view_channel=True, connect=True,
                                                            speak=False, stream=True)}}),
            ("voice", "pomodoro-room", {"user_limit": 25}),
            ("voice", "discussion", {"user_limit": 10}),
        ]),
        ("👥 HIGH SCHOOL GROUPS", base(HIDE, HIDE), []),
        ("👥 UNIVERSITY GROUPS", base(HIDE, HIDE), []),
        ("🛠 SUPPORT", base(HIDE, SEE_SEND), [
            ("text", "help-desk", {"ow": {ev: SEE_SEND}}),
            ("forum", "faq", {"ow": {R["Member"]: READ_ONLY}}),
            ("forum", "feedback", {"available_tags": tags("Idea", "Planned", "Done",
                                                          moderated=("Planned", "Done"))}),
            ("forum", "bug-report", {"topic": "Lệnh nào · Bạn làm gì · Mong đợi gì · Ảnh chụp"}),
        ]),
    ]

    print("[2/5] Categories & channels")
    CH = {}
    community_done = "COMMUNITY" in guild.features
    for cat_name, cat_ow, channels in LAYOUT:
        cat = discord.utils.get(guild.categories, name=cat_name)
        if cat is None:
            cat = await guild.create_category(cat_name, overwrites=cat_ow)
            log(f"+ {cat_name}")
        for kind, name, opts in channels:
            existing = discord.utils.get(cat.channels, name=name)
            if existing:
                CH[name] = existing
                continue
            opts = dict(opts)
            ow = dict(cat_ow)
            ow.update(opts.pop("ow", {}))
            if kind in ("text", "news"):
                # kênh news tạo dạng text trước, đổi sang Announcement sau khi bật Community
                ch = await guild.create_text_channel(name, category=cat, overwrites=ow, **opts)
            elif kind == "forum":
                ch = await guild.create_forum(name, category=cat, overwrites=ow, **opts)
            else:
                ch = await guild.create_voice_channel(name, category=cat, overwrites=ow, **opts)
            CH[name] = ch
            log(f"+ {kind:5} #{name}")
        # Bật Community ngay khi đã có #rules và #mod-chat (forum/announcement cần Community)
        if cat_name == "🛡 STAFF" and not community_done:
            await enable_community(guild, CH)
            community_done = True

    # ── 3. Server settings ──
    print("[3/5] Server settings")
    ann = CH["announcements"]
    if ann.type != discord.ChannelType.news:
        await ann.edit(type=discord.ChannelType.news)
        log("#announcements → Announcement channel")
    staff = discord.utils.get(guild.categories, name="🛡 STAFF")
    await staff.edit(position=len(guild.categories) - 1)
    log("STAFF chuyển xuống cuối")
    await guild.edit(
        default_notifications=discord.NotificationLevel.only_mentions,
        system_channel=CH["welcome"],
    )
    log("Notifications = only @mentions; welcome = #welcome")

    # ── 4. AutoMod ──
    print("[4/5] AutoMod")
    await setup_automod(guild, R, CH, log)

    # ── 5. Onboarding + nội dung ──
    print("[5/5] Onboarding & nội dung #welcome, #rules")
    await setup_onboarding(guild, R, CH, log)
    if not [m async for m in CH["rules"].history(limit=1)]:
        msg = await CH["rules"].send(RULES)
        await msg.pin()
        msg = await CH["welcome"].send(WELCOME.format(rules=CH["rules"].id, bot=CH["start-here-bot"].id))
        await msg.pin()
        log("Đã đăng & ghim nội dung #welcome, #rules")


async def enable_community(guild, CH):
    await guild.edit(
        community=True,
        rules_channel=CH["rules"],
        public_updates_channel=CH["mod-chat"],
        verification_level=discord.VerificationLevel.medium,
        explicit_content_filter=discord.ContentFilter.all_members,
    )
    print("  ✓ Community ON · Verification Medium · Explicit filter: all members")


async def setup_automod(guild, R, CH, log):
    existing = {r.name for r in await guild.fetch_automod_rules()}
    exempt = [R["Admin"], R["Moderator"]]
    T, A = discord.AutoModRuleTriggerType, discord.AutoModRuleActionType

    def actions(msg):
        return [discord.AutoModRuleAction(type=A.block_message, custom_message=msg),
                discord.AutoModRuleAction(type=A.send_alert_message, channel_id=CH["bot-logs"].id)]

    rules = [
        ("Bad words (EN preset)", discord.AutoModTrigger(
            type=T.keyword_preset, presets=discord.AutoModPresets.all()), "Tin nhắn chứa từ ngữ không phù hợp."),
        ("Bad words (VI)", discord.AutoModTrigger(
            type=T.keyword, keyword_filter=["địt*", "đụ*", "lồn", "cặc", "đéo", "vcl", "vkl", "đmm", "dmm", "clm", "đĩ"]),
         "Tin nhắn chứa từ ngữ không phù hợp."),
        ("Mention spam (>5)", discord.AutoModTrigger(
            type=T.mention_spam, mention_limit=5, mention_raid_protection=True), "Không tag quá 5 người."),
        ("Spam", discord.AutoModTrigger(type=T.spam), None),
        ("Links ngoài whitelist", discord.AutoModTrigger(
            type=T.keyword, regex_patterns=[r"https?://\S+"],
            allow_list=["*youtube.com*", "*youtu.be*", "*wikipedia.org*", "*khanacademy.org*",
                        "*desmos.com*", "*github.com*", "*docs.google.com*", "*drive.google.com*",
                        "*discord.com*", "*tenor.com*", "*vinuni.edu.vn*"]),
         "Link này chưa được cho phép. Hỏi mod nếu cần."),
    ]
    for name, trigger, msg in rules:
        if name in existing:
            continue
        acts = actions(msg) if msg else [discord.AutoModRuleAction(type=A.block_message),
                                         discord.AutoModRuleAction(type=A.send_alert_message,
                                                                   channel_id=CH["bot-logs"].id)]
        try:
            await guild.create_automod_rule(
                name=name, event_type=discord.AutoModRuleEventType.message_send,
                trigger=trigger, actions=acts, enabled=True, exempt_roles=exempt)
            log(f"+ {name}")
        except discord.HTTPException as e:
            log(f"! Bỏ qua '{name}': {e.text}")


async def setup_onboarding(guild, R, CH, log):
    O, T = discord.OnboardingPromptOption, discord.OnboardingPromptType
    prompts = [
        discord.OnboardingPrompt(type=T.multiple_choice, title="Bạn đang học cấp nào? / Your level", options=[
            O(title="High School", emoji="🏫", roles=[R["High School"], R["Member"]]),
            O(title="University", emoji="🎓", roles=[R["University"], R["Member"]]),
        ]),
        discord.OnboardingPrompt(type=T.multiple_choice, title="Ngôn ngữ / Language", single_select=False, options=[
            O(title="English", emoji="🇬🇧", roles=[R["EN"]]),
            O(title="Tiếng Việt", emoji="🇻🇳", roles=[R["VI"]]),
        ]),
        discord.OnboardingPrompt(type=T.dropdown, title="Múi giờ / Time zone", options=[
            O(title=tz, roles=[R[tz]]) for tz in TIMEZONES
        ]),
        discord.OnboardingPrompt(type=T.multiple_choice, title="Môn học / Subjects", single_select=False,
                                 required=False, options=[
            O(title="Math", emoji="📐", roles=[R["Math"]]),
            O(title="Physics", emoji="⚛️", roles=[R["Physics"]]),
            O(title="Computer Science", emoji="💻", roles=[R["CS"]]),
            O(title="English", emoji="📝", roles=[R["English"]]),
        ]),
    ]
    defaults = [CH[n] for n in ("welcome", "rules", "server-guide", "announcements", "help-desk")]
    for enabled in (True, False):
        try:
            await guild.edit_onboarding(prompts=prompts, default_channels=defaults, enabled=enabled)
            log(f"Onboarding: đã tạo 4 câu hỏi ({'BẬT' if enabled else 'đang TẮT – xem ghi chú'})")
            return
        except discord.HTTPException as e:
            last = e.text
    log(f"! Không tạo được Onboarding qua API: {last}")


async def main():
    if not TOKEN or not GUILD_ID:
        raise SystemExit("Thiếu DISCORD_TOKEN hoặc GUILD_ID trong file .env")
    client = discord.Client(intents=discord.Intents.default())

    @client.event
    async def on_ready():
        try:
            guild = client.get_guild(GUILD_ID) or await client.fetch_guild(GUILD_ID)
            print(f"Đang dựng server: {guild.name}")
            await build(guild)
            print("\n✅ Xong! Xem các bước làm tay còn lại trong README.")
        finally:
            await client.close()

    await client.start(TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
