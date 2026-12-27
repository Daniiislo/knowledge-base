# Kế hoạch làm dashboard cho Knowledge Base

Trạng thái: đã làm xong, chờ chủ dự án xem diff. Kế hoạch này thực hiện [spec](../specs/2026-12-27-kb-dashboard.vi.md). [Bản tiếng Anh](2026-12-27-kb-dashboard.md) là bản chuẩn.

| File | Thay đổi |
| --- | --- |
| `tools/knowledge_base/read/dashboard.py` | Gom quy tắc, trích dẫn và trạng thái nguồn, rồi ghi trang. |
| `tools/knowledge_base/read/dashboard.html` | Bố cục, giao diện và hành vi của trang. |
| `tools/knowledge_base/__main__.py` | Thêm lệnh `dashboard`. |
| `plugins/kb/runtime/knowledge.py` | Yêu cầu đường dẫn tuyệt đối cả trong các tùy chọn dạng danh sách. |
| `plugins/kb/skills/build-knowledge/SKILL.md` | Gợi ý trang này cho người duyệt. |
| `tests/test_kb_dashboard.py` | Ca giả cho từng quy tắc hiển thị. |

1. Viết test chưa đạt qua lối vào dòng lệnh.
2. Viết lệnh và trang.
3. Mở trang với hai bản nháp riêng tư ở ngoài repo, và so mọi trích dẫn với file.
4. Chạy lại bộ test có sẵn và so với mốc.

## Rủi ro

| Rủi ro | Cách xử lý |
| --- | --- |
| Dấu xanh bị hiểu là "quy tắc đúng". | Ghi rõ giới hạn ngay cạnh các kiểm tra. Không bao giờ dùng từ đúng hoặc đã duyệt cho một quy tắc. |
| Nội dung nguồn chèn script. | Nhúng dưới dạng dữ liệu đã thoát ký tự, hiển thị dưới dạng chữ và chặn mạng trong trang. |
| Trang riêng tư nằm lẫn trong repo. | Dùng lại bước kiểm tra vốn giữ bản ghi riêng tư ở ngoài thư mục nguồn và công cụ này. |

## Điểm dừng hiện tại

- Test: 12 test mới đạt trên macOS.
- Hai bản nháp riêng tư trên một trang: 74 quy tắc và 206 trích dẫn. Một script riêng đọc mọi đoạn được trích từ file, và cả 206 khớp với dữ liệu của trang. Kiểm tra trong trình duyệt xác nhận trang hiện đúng nội dung và tô đúng các dòng đó.
- Sửa một dòng trong một tài liệu riêng tư: trang đánh dấu 1/19 file đã đổi, ẩn nội dung của 22 trích dẫn thuộc file đó và giữ 84 trích dẫn còn lại.
- Trình duyệt: bốn phần được mở trong một trình duyệt nhân Chromium ở chiều rộng 1440 và 390 pixel. Phần Quy tắc và Nguồn cũng được xem ở nền tối. Không có thông báo nào trong console.
- Chưa chạy: Windows, Python 3.14, plugin đã cài và các trình duyệt khác.
- Việc tiếp theo: chủ dự án dùng thử trang và xem diff.

## Quy tắc khi làm

- Giữ logic dùng một lần ngay tại chỗ gọi. Không bao giờ tách hàm chỉ để phục vụ test.
- Không đưa tài liệu, tên và trích đoạn riêng tư vào repo.
