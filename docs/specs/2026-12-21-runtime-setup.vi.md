# Chuẩn bị runtime cho plugin Knowledge Base

[Bản tiếng Anh](2026-12-21-runtime-setup.md)

## Luồng người dùng
1. Cài plugin thử gọn nhẹ và chọn các đường dẫn tương đối được Git theo dõi.
2. Chạy `kb:setup`. Tool kiểm tra máy và phạm vi được duyệt, báo công cụ có sẵn và gói còn thiếu kèm phiên bản, dung lượng tải. Không gửi nội dung project cho máy chủ phân phối.
3. Nếu thiếu gói, dừng trước khi tải, cài hay ghi graph. Skill hỏi người dùng duyệt đúng danh sách. Kế hoạch đổi thì phải hỏi lại.
4. Xác minh, lưu cache an toàn cho từng gói cần thiết, kiểm tra lại rồi gọi `kb:init`; không ghi đè graph. Nếu đã đủ công cụ thì không cần xin phép tải.
5. Dùng graph để tra đích của một lời gọi xuyên file.

## Phạm vi và quyết định
- Nghiệm thu Windows x64, Python 3.14, Git và repo C# + TSX. Kiểm riêng repo chỉ C# không cần công cụ JavaScript. Chỉ kiểm tra yêu cầu của máy, không tự cài. Giữ chế độ Vue thử hiện tại, chưa mở rộng phân phối Vue.
- Adapter khai báo khả năng công cụ cần có, setup và init dùng cùng bước chọn. Ưu tiên gói đã duyệt hoặc công cụ tin cậy tương thích; chỉ tải đúng phần thiếu đã ghim phiên bản. Có Node chưa đủ để chạy TypeScript. Không chạy công cụ hay cấu hình của repo được quét.
- Tách gói khỏi plugin. Catalog của bên duy trì ghim vị trí, dung lượng, SHA-256 và checksum từng file. Cache theo gói, phiên bản và checksum. Nguồn có thể là release đã duyệt hoặc gói offline ráp để thử. Đợt này không phát hành; báo rõ nếu chưa có catalog công khai.
- Tách lập kế hoạch không ghi dữ liệu, duyệt đúng kế hoạch, kiểm tra lại, cài có xác minh và init. Khi thiếu công cụ bắt buộc, không tự chuyển sang bộ phân tích yếu hơn. Tổ chức runner theo workflow, comment ngắn cho các ràng buộc không hiển nhiên.
- Nghiệm thu: không duyệt thì không tải/ghi; dùng lại gói tin cậy; gói sai hoặc đổi bị chặn trước khi chạy; repo hỗn hợp tạo đúng cạnh C# và TSX; phạm vi chỉ C# không đòi gói dư. Thử từ plugin ráp mới và phân biệt gọi host với chạy runner.
