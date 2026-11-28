# IELTS Speaking Practice — bản không lưu dữ liệu

Ứng dụng luyện nói: chọn câu hỏi → ghi âm → đọc/sửa transcript → nhận feedback từ Groq, gồm ba tiêu chí ngôn ngữ và **Answer development**. Không cần tài khoản; không có database, lịch sử hay My progress trong bản public. Kết quả chỉ ở bộ nhớ tab, tải lại trang sẽ mất.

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

Bản ghi tối đa 4 MiB để phù hợp Vercel Hobby. Trình duyệt ưu tiên Opus và có PCM fallback cho thiết bị không hỗ trợ. Audio xử lý trong bộ nhớ, không lưu file trong bản cloud. Phần nhận xét dùng Groq; hạn mức key được chia sẻ giữa những người dùng link.

## Cấu trúc

- `app/public.py`: FastAPI không DB, dùng cho Vercel và `run.py`.
- `app/config.py`: cấu hình backend và key.
- `app/assets/questions_q3_2026.json`: bộ 571 câu hỏi đi kèm.
- `web/`: ghi âm, transcript và feedback.
- `pyproject.toml`, `vercel.json`: cấu hình FastAPI/Vercel.
- `scripts/package_vercel.py`: đóng gói theo danh sách cho phép, loại secret và dữ liệu.
- `app/main.py`, `app/db.py` và `data/`: bản cũ/dữ liệu local được giữ lại trên máy; không được bản public import và không vào ZIP deploy.

Đây là công cụ luyện tập độc lập, điểm ước lượng không phải kết quả IELTS chính thức. Bộ câu hỏi là tài liệu luyện tập do người dùng cung cấp, không phải câu hỏi thi chính thức.

## Kiểm thử

```powershell
python -m unittest discover -s tests -q
node --test tests/audio_ui.test.cjs
python -m tests.browser_ielts_check
python -m tests.browser_audio_check --channel chrome --seconds 3
python scripts/package_vercel.py
```

Kiểm thử dùng dữ liệu giả lập và cơ sở dữ liệu tạm cho các kiểm thử hồi quy bản cũ; bản public không dùng DB.
