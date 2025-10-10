# Hệ thống client Đường Lên Đỉnh Olympia

Dự án cung cấp một máy chủ điều phối và 6 client theo đúng mô tả chương trình Đường Lên Đỉnh Olympia:

- **Cổng 9100** – Quản trị viên điều khiển trò chơi.
- **Cổng 9101** – Màn hình trình chiếu tổng quan.
- **Cổng 9102 – 9105** – Bốn thí sinh.

Tất cả các thành phần đều là ứng dụng dòng lệnh sử dụng `asyncio`, giao tiếp bằng JSON qua TCP.

## Chuẩn bị môi trường

Yêu cầu Python 3.10 trở lên. Không cần cài đặt thư viện ngoài chuẩn.

Tạo môi trường ảo (khuyến nghị):

```bash
python -m venv .venv
source .venv/bin/activate
```

## Chạy máy chủ

```bash
python -m server.main
```

Máy chủ sẽ tự động nạp bộ câu hỏi mẫu từ `data/questions.json` và khởi động các cổng.

## Chạy các client

Ở mỗi cửa sổ terminal riêng, chạy:

```bash
# Quản trị viên
python -m clients.admin.client

# Màn hình trình chiếu
python -m clients.display.client

# Thí sinh 1 đến 4
python -m clients.contestant1.client
python -m clients.contestant2.client
python -m clients.contestant3.client
python -m clients.contestant4.client
```

Hoặc để thử nghiệm nhanh toàn bộ 6 client trong cùng một cửa sổ, sử dụng script tiện ích:

```bash
./run_all_clients.py
```

Các client cho thí sinh cung cấp các lệnh `answer`, `buzz`, `solve`, `state`, `help`, `quit` để thao tác theo luật. Ngoài ra có thể gõ trực tiếp đáp án (không cần tiền tố `answer`), nhập `!` để bấm chuông nhanh hoặc dùng cửa sổ phụ với nút "Bấm chuông". Client quản trị viên có đầy đủ menu điều khiển các phần thi.

## Cấu trúc dự án

```
server/
  config.py          # Cấu hình cổng
  game_engine.py     # Toàn bộ logic tính điểm cho 5 phần thi
  main.py            # Máy chủ TCP, quản lý kết nối và phát state
clients/
  common/            # Lớp nền tảng cho các client
  admin/             # Client điều khiển
  display/           # Client trình chiếu
  contestant*/       # 4 client thí sinh
```

## Tùy biến dữ liệu câu hỏi

File `data/questions.json` chứa bộ câu hỏi mẫu cho từng phần thi. Có thể chỉnh sửa hoặc thay thế bằng nội dung mới, sau đó trong client quản trị viên sử dụng lệnh `load default` để nạp lại.

Trong khi vận hành, quản trị viên có thể gõ lệnh `add` để mở trình hướng dẫn thêm câu hỏi mới cho từng phần thi hoặc cập nhật từ khóa chướng ngại vật mà không cần khởi động lại hệ thống.

File `data/media.json` định nghĩa phông nền và nhạc nền (OST định dạng MP3) cho từng phần thi. Các đường dẫn trong file này được phát xuống client trình chiếu để hiển thị/phát nhạc tương ứng.

## Ghi chú vận hành

- Máy chủ tự động phát trạng thái tới tất cả client mỗi 0.1 giây để đảm bảo đồng bộ điểm số.
- Các thí sinh có thể thay đổi đáp án trước khi Quản trị viên khóa câu hỏi.
- Trong phần Tăng tốc, hệ thống tính thời gian trả lời dựa trên mốc nhận câu hỏi để phân hạng tự động.
- Phần Về đích hỗ trợ ngôi sao hy vọng, quyền trả lời của thí sinh khác và trừ điểm theo mô tả.
- Phần Câu hỏi phụ sử dụng cơ chế bấm chuông nhanh, ghi nhận đáp án đầu tiên.

