# Kế hoạch đưa tài liệu PDF vào KB

Trạng thái: chủ dự án đã duyệt ngày 2026-12-27. Kế hoạch này thực hiện [spec đưa PDF vào KB](../specs/2026-12-27-pdf-document-intake.vi.md). [Bản tiếng Anh](2026-12-27-pdf-document-intake.md) là bản chuẩn.

| File | Thay đổi |
| --- | --- |
| `tools/knowledge_base/intake/pdf.py` | Chuyển một PDF có cấu trúc và báo phần bị mất. |
| `tools/knowledge_base/__main__.py` | Thêm lệnh `convert-pdf`. |
| `plugins/kb/runtime/knowledge.py` | Cho phép lệnh chạy không cần Git, vì nó không đọc repo nào. |
| `plugins/kb/skills/build-knowledge/` | Mô tả khi nào cần chuyển PDF và cách đọc báo cáo. |
| `tests/test_kb_pdf.py`, `tests/fixtures/kb_pdf/` | Cấu trúc giả dạng chữ và một PDF giả có cấu trúc. |

1. Viết test chưa đạt qua lệnh `convert-pdf`. Chương trình Poppler giả in ra cấu trúc giả, nên phần lớn test không cần cài đặt gì.
2. Viết bộ chuyển đổi cho tới khi test đạt, rồi chạy test với Poppler thật.
3. Chuyển hai đặc tả riêng tư ở ngoài repo. So mã yêu cầu và từ ngữ với lớp chữ của PDF.
4. Đăng ký và tách kết quả bằng các lệnh hiện có.
5. Chạy lại bộ test có sẵn và so với mốc.

## Rủi ro

| Rủi ro | Cách xử lý |
| --- | --- |
| Poppler đổi định dạng đầu ra. | Ghi phiên bản Poppler trong báo cáo. Báo lỗi khi đầu ra không có cấu trúc đã biết. |
| Ô được ghép hoặc điền thêm làm đổi nghĩa. | Chỉ ghép ở chỗ ngắt trang, đánh dấu ô được điền và đếm cả hai trong báo cáo. |
| Nội dung thiếu trong cấu trúc. | So với lớp chữ và báo các từ không có. |

## Điểm dừng hiện tại

- Test: 16 test đạt trên macOS với Python 3.13 và Poppler 26.08.0, gồm một test dùng Poppler thật.
- Hai đặc tả riêng tư dài 41 và 32 trang: 95/95 và 74/74 yêu cầu có mã thành dòng riêng. Đã ghép bảy dòng bị ngắt trang. Từ duy nhất không có trong kết quả là một mã bị nối qua chỗ xuống dòng. Hai lần chạy cho file giống hệt nhau.
- Bản sửa sau merge theo review: tiêu đề của dòng, tiêu đề phủ nhiều cột và ô gộp cả dòng lẫn cột đều giữ giá trị đúng dưới tiêu đề của nó. 24 test đạt trên Windows x64 với Python 3.14 và Poppler 26.09.0. Chưa chuyển lại hai đặc tả riêng tư.
- Chưa chạy: plugin đã cài, các bản Poppler ngoài hai bản này, và PDF xuất từ công cụ khác ngoài Word và Chrome.
- Việc tiếp theo: phát hiện thay đổi của tài liệu theo từng khối, để sửa một dòng không đánh dấu mọi claim trích dẫn tài liệu đó. Phần này cần phê duyệt riêng.

## Quy tắc khi làm

- Giữ logic dùng một lần ngay tại chỗ gọi. Không bao giờ tách hàm chỉ để phục vụ test.
- Không đưa tài liệu, tên và trích đoạn riêng tư vào repo.
