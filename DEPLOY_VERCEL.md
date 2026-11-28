# Deploy IELTS Speaking Practice lên Vercel

Bản này không dùng database, không đăng nhập và không lưu lịch sử. Câu hỏi đọc từ JSON đi kèm; người dùng ghi âm, xem transcript rồi nhận feedback từ Groq. Kết quả chỉ ở trong tab đang mở. Tải lại hoặc đóng tab sẽ mất kết quả hiện tại.

## Deploy bằng dashboard

1. Giải nén `artifacts/ielts-vercel-ready.zip`, đưa **nội dung bên trong** lên một Git repository của bạn.
2. Vào Vercel → **Add New → Project**, import repository. Root Directory là thư mục chứa `pyproject.toml` và `vercel.json`.
3. Chọn framework **FastAPI** nếu Vercel chưa tự nhận diện. Không đặt Output Directory cho frontend tĩnh.
4. Trong **Environment Variables**, thêm `GROQ_API_KEY` bằng key riêng của bạn, chọn Production và Preview. Có thể giữ các model mặc định; không cần upload file `.env`.
5. Bấm **Deploy**. Mở link HTTPS Vercel trả về, cho phép microphone, chọn câu hỏi và nói thử.
6. Sau khi đổi key trên dashboard, **Redeploy** để deployment mới nhận key.

Có thể deploy bằng CLI sau khi tự đăng nhập: `npx vercel login`, rồi `npx vercel --prod` trong thư mục đã giải nén.

## Cấu hình

- Entrypoint: `app.public:app`, được khai báo trong `pyproject.toml`. `index.py` cũng export cùng app.
- Hosting chạy key ở backend; key không nằm trong HTML/JavaScript hay API config trả về trình duyệt.
- Local: giữ `.env` hiện tại hoặc chép `app/.env.example` thành `app/.env`; file trong `app/` được ưu tiên. Không cần đặt `VERCEL=1` khi chạy local.
- Vercel tự đặt `VERCEL=1`; lúc đó app đọc key từ Environment Variables của Vercel.
- Upload tối đa **4 MiB**. Trình duyệt ưu tiên Opus; PCM fallback 16 kHz cho câu trả lời tối đa 120 giây cũng nằm trong giới hạn này.
- Transcription và feedback là hai request riêng; thử lại feedback chỉ gửi văn bản, không tải audio lần nữa.
- Gói Hobby mặc định với Fluid compute có thời gian tối đa 300 giây; manifest đặt 300 giây, timeout Groq mặc định 250 giây.
- Các người dùng dùng chung hạn mức Groq của key backend.

## Chạy local

```powershell
python -m pip install -r requirements.txt
python run.py
```

Mở http://127.0.0.1:6969. Không tạo DB hoặc ghi kết quả. Phần DB cũ và dữ liệu trên máy không bị xóa; chúng không có trong ZIP deploy và không được bản public import.

## Kiểm tra sau deploy

- `/api/health` trả `storage: "none"`.
- `/api/config` có `history_storage: false`, `ai_enabled: true` sau khi đặt key.
- Ghi âm ngắn, bấm **Show what I said**, xem transcript, rồi bấm **Analyze my answer**.
- Có đủ ba tiêu chí ngôn ngữ, **Answer development** và **What you said**.
- `/api/attempts` và `/api/stats` trả 404.
- Nếu 401: thay key Groq trên Vercel và redeploy; không gửi key trong chat.

Tài liệu nền tảng: [FastAPI trên Vercel](https://vercel.com/docs/frameworks/backend/fastapi), [biến môi trường](https://vercel.com/docs/environment-variables), [giới hạn Functions](https://vercel.com/docs/functions/limitations).
