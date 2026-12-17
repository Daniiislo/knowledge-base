# Triển khai điều hướng script package.json v1

[Bản tiếng Anh](2026-12-17-package-json-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-package-json-navigation-v1.vi.md).

1. Xác nhận ranh giới tên file/đọc file và dạng lệnh theo phạm vi với reviewer độc lập. Viết oracle CLI đang đỏ cho vị trí gốc, cạnh đúng, lệnh không nối và input lỗi/quá lớn.
2. Đăng ký adapter theo tên file chính xác trước khi đọc. Dùng bộ đọc thư viện chuẩn JSON nghiêm ngặt, có giới hạn, lấy span key script trực tiếp, phát hiện trùng key đã giải mã và ghi chẩn đoán ổn định.
3. Chỉ nối script literal trong cùng manifest và file Node được phép chính xác trong cùng package. Không xuất giá trị manifest tùy ý hoặc câu lệnh ra graph.
4. Chạy test tập trung, regression đầy đủ, so từng byte output định dạng khác, đối chiếu Graphify **0.9.130** code-only trên cùng fixture và kiểm cạnh script trên mã công khai đã chốt phiên bản. Review độc lập lần cuối.
5. Ghi bằng chứng song ngữ và giới hạn chưa xử lý, chỉ commit local khi qua đủ gate. Không thực thi, push, cài dependency hoặc dùng mã khách hàng.

Tham khảo [thư mục làm việc của script npm](https://docs.npmjs.com/cli/v11/using-npm/scripts#working-directory-for-scripts).
