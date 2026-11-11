# StudyBuddy bot – AI riêng cho từng nhóm học

Mỗi kênh nhóm (trong 👥 HIGH SCHOOL GROUPS / 👥 UNIVERSITY GROUPS) có AI riêng:
hồ sơ nhóm riêng (môn, mục tiêu, lịch, ngôn ngữ) + bộ nhớ 20 tin gần nhất của riêng nhóm đó.

## Cài đặt
1. Lấy API key miễn phí: aistudio.google.com → 🔑 API keys → copy key (dạng AIza...).
2. Copy `.env.example` thành `.env`, điền DISCORD_TOKEN, GUILD_ID (giống file setup) và GEMINI_API_KEY.
3. Chạy:
   ```
   python -m pip install -r requirements.txt
   python bot.py
   ```
   Thấy `✅ StudyBuddy online` là bot đã chạy. Tắt cửa sổ Terminal = bot offline.

## Thử ngay
1. Ở kênh bất kỳ gõ `/group-create` → chọn University → bot tạo G-001 (role + #g001-chat + 🔊g001-room) và thêm bạn vào.
2. Vào #g001-chat: `/ai-setup subject:Calculus goal:Qua môn giữa kỳ language:Vietnamese`
3. Hỏi: `/ask Đạo hàm của x^2 sin x là gì?` hoặc tag `@StudyBuddy ...`
4. `/ai-profile` xem AI biết gì về nhóm, `/ai-reset` xoá bộ nhớ (Mod/Admin), `/group-add` thêm người.

## Ghi chú
- Mỗi người 20 lượt hỏi/ngày (đổi DAILY_LIMIT trong .env).
- Model mặc định gemini-3.8-flash (gói free). Nếu báo hết lượt: AI_MODEL=gemini-3.5-flash-lite (giới hạn rộng hơn).
- Dữ liệu lưu trong file studybuddy.db cạnh bot.py – đừng xoá nếu muốn AI nhớ nhóm.
