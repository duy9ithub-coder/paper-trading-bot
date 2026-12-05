# Hướng dẫn cài đặt và chạy dự án

Hướng dẫn này dành cho Windows và bổ sung riêng cho `README-VI.md`. Dashboard có thể chạy độc lập với dữ liệu backtest đã có; backend Alpaca là tùy chọn.

## 1. Yêu cầu

- Python 3
- Node.js và npm
- Git Bash hoặc WSL nếu muốn chạy script `run_all.sh`
- Tùy chọn: JDK 17 và Flink 1.19.1 để chạy lại job Flink
- Tùy chọn: tài khoản Alpaca Paper Trading và API key để dùng Live Backtest

Mở PowerShell tại thư mục dự án:

```powershell
cd D:\flink-topic4-merged
python --version
node --version
npm --version
```

## 2. Cài dashboard

Cài các package của dashboard (thực hiện lần đầu hoặc sau khi thay đổi dependencies):

```powershell
cd D:\flink-topic4-merged\dashboard
npm install
```

### Chạy dashboard ở chế độ phát triển

```powershell
npm run dev -- --host 127.0.0.1
```

Mở địa chỉ Vite hiển thị trong terminal, thường là <http://localhost:5173>.

### Build và chạy dashboard tĩnh

```powershell
npm run build
python -m http.server 8080 --bind 127.0.0.1 --directory dist
```

Mở <http://localhost:8080>. Nếu `dashboard\dist\index.html` đã tồn tại và không cần build lại, có thể bỏ qua `npm install` và `npm run build`, rồi chạy server từ thư mục dự án:

```powershell
cd D:\flink-topic4-merged
python -m http.server 8080 --bind 127.0.0.1 --directory dashboard\dist
```

## 3. Chạy backend Alpaca (tùy chọn)

Mở một terminal PowerShell riêng:

```powershell
cd D:\flink-topic4-merged\server
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8005
```

Backend đọc API key từ `server\.env` hoặc biến môi trường. File `.env` dùng định dạng `KEY=VALUE`, ví dụ:

```text
ALPACA_API_KEY=your-paper-api-key
ALPACA_SECRET_KEY=your-paper-secret-key
```

Tên `ALPACA_API_SECRET` cũng được hỗ trợ thay cho `ALPACA_SECRET_KEY`. Dùng key Paper Trading; không đưa key vào mã nguồn, tài liệu, ảnh chụp hoặc Git. Giữ terminal backend mở trong lúc sử dụng Live Backtest.

Kiểm tra backend tại <http://127.0.0.1:8005/api/health>. Khi trường `alpaca_keys_configured` là `true`, backend đã đọc được cả hai giá trị; điều đó chưa xác nhận key được Alpaca chấp nhận. Nếu backtest báo `401 Unauthorized`, kiểm tra key/secret có cùng một cặp Paper Trading và khởi động lại backend sau khi sửa `.env`.

## 4. Chạy lại backtest và build toàn bộ dữ liệu

Nếu muốn tính lại các kết quả backtest và tạo lại dữ liệu dashboard, mở Git Bash tại thư mục dự án:

```bash
bash run_all.sh
```

Script chạy các backtest, xuất dữ liệu dashboard và build frontend. Nếu không có JDK/Flink phù hợp, script sẽ dùng các tín hiệu đã có trong dự án. Sau khi hoàn tất, mở dashboard tĩnh theo hướng dẫn ở mục 2.

## 5. Đóng các dịch vụ

Trong mỗi terminal đang chạy server, nhấn `Ctrl+C`. Dashboard và backend chạy riêng; đóng một terminal không tự đóng terminal còn lại.

