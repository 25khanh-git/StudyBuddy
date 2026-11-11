# StudyBuddy – Dựng server Discord bằng script

## 1. Tạo server trống (30 giây)
Discord → nút **+** bên trái → **Create My Own** → **For me and my friends** → đặt tên `StudyBuddy` → Create.

## 2. Tạo bot & lấy token
1. Vào https://discord.com/developers/applications → **New Application** → đặt tên `StudyBuddy`.
2. Tab **Bot** → **Reset Token** → copy token (giữ bí mật, không gửi cho ai).
3. Tab **OAuth2 → URL Generator**: tick `bot` + `applications.commands`; Bot Permissions tick **Administrator** → mở link được tạo → chọn server StudyBuddy → Authorize.

## 3. Lấy Server ID
Discord → User Settings → Advanced → bật **Developer Mode** → chuột phải vào server → **Copy Server ID**.

## 4. Chạy script
```bash
cd studybuddy-setup
pip install -r requirements.txt
copy .env.example .env      # (macOS/Linux: cp .env.example .env)
# mở .env, điền DISCORD_TOKEN và GUILD_ID
python setup_server.py
```
Mất khoảng 1 phút. Chạy lại được nếu bị lỗi giữa chừng (bỏ qua cái đã có).

## Script tự làm
- 21 role (Admin, Moderator, Mentor, Premium, cấp học, môn, múi giờ, EN/VI, Member)
- 10 category, ~35 kênh (text, forum có tag, voice có giới hạn người), quyền theo role
- Bật Community, Verification Medium, lọc media cho mọi người, thông báo mặc định chỉ @mention
- 5 luật AutoMod (từ xấu EN/VI, tag >5 người, spam, link lạ) → báo vào #bot-logs
- 4 câu hỏi Onboarding (cấp học → gán luôn @Member, ngôn ngữ, múi giờ, môn học)
- Đăng & ghim nội dung #welcome và #rules

## Làm tay sau khi chạy (Server Settings)
1. **Roles**: kéo role **@Admin** lên trên cùng và gán cho bạn + co-founder. Role của bot (StudyBuddy) phải nằm trên mọi role khác.
2. **Onboarding**: Discord yêu cầu ≥7 kênh mặc định mà @everyone thấy (≥5 kênh được chat). Thiết kế hiện tại chỉ cho @everyone thấy START HERE + #help-desk, nên nếu script báo Onboarding đang *TẮT*, bạn cần chọn 1 trong 2:
   - Cho @everyone thấy thêm khu COMMUNITY/STUDYBUDDY (dùng Rules Screening làm "cổng"), hoặc
   - Giữ nguyên và dùng câu hỏi Onboarding/Channels & Roles để mở khu vực.
3. **Rules Screening**: Safety Setup → bật "Members must accept rules".
4. Viết nội dung #server-guide và các bài trong forum **faq** khi bot có đủ lệnh.
5. Ghim nhắc "tắt *Allow DMs from server members*" trong #welcome nếu muốn.

Sau khi xong có thể đổi quyền bot từ Administrator xuống: Manage Roles, Manage Channels, Move Members, Manage Messages.
