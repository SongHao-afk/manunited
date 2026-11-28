# IELTS Speaking Practice — Vercel và lịch sử trên trình duyệt

Ứng dụng luyện nói: chọn câu hỏi → ghi âm → đọc/sửa transcript → nhận feedback từ Groq, gồm ba tiêu chí ngôn ngữ và **Answer development**. Không cần tài khoản hoặc database máy chủ. **Practice history** và **My progress** lưu bằng IndexedDB trong trình duyệt; tải lại trang vẫn xem được transcript, feedback và tiến độ. Audio chỉ giữ trong tab, không lưu vào lịch sử.

## Deploy Vercel

Dùng [hướng dẫn deploy](DEPLOY_VERCEL.md). File ZIP nguồn sạch được tạo ở `artifacts/ielts-vercel-ready.zip`; đưa nội dung ZIP lên Git repository và import vào Vercel.

Chỉ cần thêm `GROQ_API_KEY` trong **Project Settings → Environment Variables**. Sau khi thay key, redeploy. Key chỉ được backend đọc; không nằm trong JavaScript trả cho người dùng.

## Chạy local

```powershell
python -m pip install -r requirements.txt
python run.py
```

Mở http://127.0.0.1:6969. Giữ `.env` hiện tại, hoặc chép `app/.env.example` thành `app/.env` và điền key. Local ưu tiên key trong file; Vercel dùng biến môi trường do dashboard cấp. Không đưa file chứa key lên Git hoặc ZIP.

## Cách sử dụng

1. Chọn Part 1, 2, 3 hoặc mock.
2. Ghi âm, hoặc nhập câu trả lời dạng văn bản.
3. Bật tùy chọn tự hiện lời nói trước khi thu, hoặc bấm **Show what I said** sau khi thu. Thao tác này cho phép gửi bản ghi tới Groq Whisper.
4. Sửa transcript nếu nhận dạng sai, rồi bấm **Analyze my answer**.
5. Xem **What you said**, độ liên quan với câu hỏi, ba tiêu chí ngôn ngữ, gợi ý **Answer development**, lỗi cụ thể và bài luyện tiếp.
6. Khi feedback lỗi, thử lại bằng transcript đang có; không cần upload audio thêm lần nữa.
7. Mở **Practice history** để xem lại/xóa bài và **My progress** để xem số bài, thời gian luyện, điểm trung bình, điểm tốt nhất và xu hướng. Chỉ câu trả lời được xác nhận đúng chủ đề, đủ điều kiện chấm mới vào trung bình ngôn ngữ.

Bản ghi tối đa 4 MiB để phù hợp Vercel Hobby. Trình duyệt ưu tiên Opus và có PCM fallback cho thiết bị không hỗ trợ. Audio xử lý trong bộ nhớ, không lưu file trong bản cloud. Phần nhận xét dùng Groq; hạn mức key được chia sẻ giữa những người dùng link.

## Lịch sử chỉ ở trình duyệt

Dữ liệu gắn với trình duyệt, thiết bị và địa chỉ web (origin) đang dùng; không đồng bộ tài khoản hay giữa các máy. Hãy dùng domain Production cố định thay vì link riêng của từng deployment. Xóa dữ liệu website, dùng chế độ riêng tư hoặc trình duyệt tự dọn bộ nhớ có thể làm mất lịch sử. Nút Clear history xóa lịch sử trên trình duyệt đó; Vercel không có bản sao để khôi phục. Nếu bộ nhớ bị chặn/đầy, feedback vẫn hiển thị và có thông báo chưa lưu.

## Cấu trúc

- `app/public.py`: FastAPI không DB, dùng cho Vercel và `run.py`.
- `app/config.py`: cấu hình backend và key.
- `app/assets/questions_q3_2026.json`: bộ 571 câu hỏi đi kèm.
- `web/`: ghi âm, transcript và feedback; `web/history.js` quản lý IndexedDB và tính My progress.
- `pyproject.toml`, `vercel.json`: cấu hình FastAPI/Vercel.
- `scripts/package_vercel.py`: đóng gói theo danh sách cho phép, loại secret và dữ liệu.
- `app/main.py`, `app/db.py` và `data/`: bản cũ/dữ liệu local được giữ lại trên máy; không được bản public import và không vào ZIP deploy.

Đây là công cụ luyện tập độc lập, điểm ước lượng không phải kết quả IELTS chính thức. Bộ câu hỏi là tài liệu luyện tập do người dùng cung cấp, không phải câu hỏi thi chính thức.

## Kiểm thử

```powershell
python -m unittest discover -s tests -q
node --test tests/audio_ui.test.cjs tests/history.test.cjs
python -m tests.browser_ielts_check
python -m tests.browser_history_check
python -m tests.browser_history_conflicts
python -m tests.browser_audio_check --channel chrome --seconds 3
python scripts/package_vercel.py
```

Kiểm thử dùng dữ liệu giả lập và cơ sở dữ liệu tạm cho các kiểm thử hồi quy bản cũ; bản public không dùng DB.
