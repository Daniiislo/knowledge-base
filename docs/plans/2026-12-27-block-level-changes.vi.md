# Kế hoạch phát hiện thay đổi theo khối

Trạng thái: chủ dự án đã duyệt ngày 2026-12-27. Kế hoạch này thực hiện [spec](../specs/2026-12-27-block-level-changes.vi.md). [Bản tiếng Anh](2026-12-27-block-level-changes.md) là bản chuẩn.

| File | Thay đổi |
| --- | --- |
| `tools/knowledge_base/intake/ingest.py` | Tính danh tính của từng khối tài liệu. |
| `tools/knowledge_base/build/drafts.py` | Ghi danh tính khối và địa chỉ của claim vào bản ghi phụ thuộc. |
| `tools/knowledge_base/contracts.py` | Kiểm tra các trường mới. Bản ghi thay đổi lên phiên bản 3. |
| `tools/knowledge_base/maintain/freshness.py` | So khối, ánh xạ địa chỉ bị dời và kiểm tra lại trước khi áp dụng. |
| `tools/knowledge_base/__main__.py` | Thêm `--recheck`, các số đếm mới và `carry-draft`. |
| `plugins/kb/skills/curate/SKILL.md` | Hướng dẫn người bảo trì đọc khối mới và claim nằm gần. |
| `tests/test_kb_block_changes.py`, `tests/test_kb_freshness.py` | Ca mới, và các kỳ vọng cũ theo cả tài liệu. |

1. Viết test chưa đạt cho từng dòng của bảng hành vi và từng ca từ chối.
2. Viết code cho tới khi test đạt, rồi sửa các test cũ khẳng định quy tắc cả tài liệu.
3. Thử sửa một dòng và chèn một dòng trên một đặc tả riêng tư ở ngoài repo.
4. Chạy lại bộ test có sẵn và so với mốc.

## Rủi ro

| Rủi ro | Cách xử lý |
| --- | --- |
| Một thay đổi thật không được đánh dấu. | Đưa tiêu đề và câu dẫn vào danh tính, coi nội dung lặp không khớp số lượng là đã đổi, và liệt kê mọi khối mới. |
| Trích dẫn bị dời trỏ sang nội dung khác. | Với claim không bị ảnh hưởng, chỉ nhận đúng địa chỉ đã ánh xạ. |
| Bản ghi cũ mất lớp bảo vệ. | Giữ quy tắc cả tài liệu khi thiếu danh tính khối. |

## Điểm dừng hiện tại

- Test: 16 test mới đạt, và 41 test bảo trì đạt với kỳ vọng mới. Các test nhận tài liệu, danh mục và snapshot vốn chỉ chạy trên Windows đã được chạy trên macOS với một module Windows giả; lỗi duy nhất cũng có khi không có thay đổi này.
- Một đặc tả riêng tư 41 trang với 35 claim: sửa một dòng đánh dấu 1 claim thay vì 18. Chèn một dòng không đánh dấu claim nào và dời 13 trích dẫn. Thêm một mục mới không đánh dấu claim nào và dời 21 trích dẫn. Sau mỗi lần trong năm lần sửa, mọi trích dẫn của claim không bị ảnh hưởng vẫn trỏ tới đúng nội dung cũ.
- Chưa chạy: Windows, Python 3.14 và plugin đã cài.
- Việc tiếp theo: chủ dự án xem diff.

## Quy tắc khi làm

- Giữ logic dùng một lần ngay tại chỗ gọi. Không bao giờ tách hàm chỉ để phục vụ test.
- Không đưa tài liệu, tên và trích đoạn riêng tư vào repo.
