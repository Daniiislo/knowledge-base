# Triển khai đồ thị JavaScript v1

[Bản tiếng Anh](2026-12-17-javascript-navigation-v1.md) · [Đặc tả](../specs/2026-12-17-javascript-navigation-v1.vi.md).

1. Kiểm tra baseline TypeScript hiện có. Thử grammar TSX với JavaScript/JSX, script và ESM, cùng cú pháp dễ nhầm như `f<T>(x)` thực chất là phép so sánh trong JavaScript.
2. Viết fixture chạy được trước khi triển khai. Kiểm tra nhãn JavaScript, lời gọi theo phạm vi, ESM, JS/TS cùng dự án, biểu thức JSX, file bị loại và các đích suy ra nhầm.
3. Đăng ký đuôi file và dùng chung ngữ cảnh trích xuất/phân giải mà không đổi ngữ nghĩa module TypeScript. Chặn liên kết khi cú pháp không đủ tin cậy; chỉ phân giải tại chỗ.
4. Chạy test tập trung và toàn bộ regression. Đối chiếu cùng fixture bằng Graphify 0.9.130 đã cài. Chạy đồ thị tĩnh trên mã công khai đã chốt phiên bản, kiểm cạnh cụ thể theo source, đo chẩn đoán và tính lặp lại.
5. Review độc lập. Báo số test và giới hạn trước commit đã được phép; không push.

Tham khảo [danh sách định dạng của Graphify](https://docs.graphify.com/open-source/features/languages) và dispatcher/resolver ở commit `27692ddcecec0e183315329e8f418a7c1ff62244`. Hai hệ thống đều tách trích xuất cấu trúc khỏi tìm liên kết; cùng đọc một đuôi file không đồng nghĩa phân giải giống nhau.
