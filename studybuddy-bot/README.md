# StudyBuddy bot – AI riêng cho từng nhóm học

Mỗi kênh nhóm (trong 👥 HIGH SCHOOL GROUPS / 👥 UNIVERSITY GROUPS) có AI riêng:
hồ sơ nhóm riêng (môn, mục tiêu, lịch, ngôn ngữ) + bộ nhớ 20 tin gần nhất của riêng nhóm đó.

## Cài đặt
1. Lấy API key miễn phí: aistudio.google.com → 🔑 API keys → copy key (dạng AIza...).
2. Tạo file `.env` từ file mẫu rồi điền DISCORD_TOKEN, GUILD_ID (giống file setup) và GEMINI_API_KEY:
   ```
   copy .env.example .env      # macOS/Linux: cp .env.example .env
   ```
3. Chạy:
   ```
   python -m pip install -r requirements.txt
   python bot.py
   ```
   Thấy `✅ StudyBuddy online` là bot đã chạy. Tắt cửa sổ Terminal = bot offline.

## Thử ngay
1. Ở kênh bất kỳ gõ `/group-create` → chọn University → bot tạo nhóm G-xxx (role + #gxxx-chat + 🔊gxxx-room) và thêm bạn vào.
2. Vào #g001-chat: `/ai-setup subject:Calculus goal:Qua môn giữa kỳ language:Vietnamese`
3. Hỏi: `/ask Đạo hàm của x^2 sin x là gì?` hoặc tag `@StudyBuddy ...`
4. `/ai-profile` xem AI biết gì về nhóm, `/ai-reset` xoá bộ nhớ (Mod/Admin), `/group-add` thêm người.

## Ghi chú
- Mỗi người 20 lượt hỏi/ngày (đổi DAILY_LIMIT trong .env).
- Model mặc định gemini-3.8-flash (gói free). Nếu báo hết lượt: AI_MODEL=gemini-3.5-flash-lite (giới hạn rộng hơn).
- Mỗi lượt chỉ bị trừ khi AI trả lời thành công; ngày tính theo giờ Việt Nam.

## Dữ liệu & log
- Dữ liệu lưu trong `studybuddy.db` cạnh bot.py (nhóm, thành viên, bộ nhớ AI, lượt hỏi, sự kiện). Đừng xoá file này.
- Khi chạy với database phiên bản cũ, bot tự sao lưu thành `studybuddy.backup-<ngày-giờ>.db` rồi chuyển dữ liệu sang cấu trúc mới.
- Log nằm trong thư mục `logs/` (`bot.log`, tự xoay vòng tối đa 5 file x 2 MB). Cảnh báo và lỗi còn được gửi vào kênh `#bot-logs`.
- `.env`, `*.db` và `logs/` không được đưa lên git (xem `.gitignore`).
