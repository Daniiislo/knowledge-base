# Đồ thị điều hướng TypeScript v1

[Bản tiếng Anh](2026-12-17-typescript-navigation-v1.md)

## Mục tiêu

Điều hướng mã TypeScript trong phạm vi được phép bằng source-map CLI hiện có. Mỗi cạnh hợp lệ phải chỉ đến khai báo cụ thể có vị trí nguồn. Giữ lời gọi chưa biết đích ở trạng thái unresolved, không đoán.

## Quyết định

Dùng grammar Tree-sitter TypeScript và TSX đã có. Dùng lại inventory, schema, query và quy ước ID. Extractor riêng ghi cú pháp, vị trí, phạm vi tên và dữ kiện module; lượt sau chỉ nối cạnh có đủ bằng chứng sau khi graph đã gán ID. Không thực thi code của project đang quét, không thêm phụ thuộc runtime Node.js/TypeScript, không đọc ngoài inventory được phép; không đổi hành vi C#.

Đối chiếu [Graphify dispatch](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extract.py) và [resolver](https://github.com/Graphify-Labs/graphify/blob/27692ddcecec0e183315329e8f418a7c1ff62244/graphify/extractors/resolution.py). Học cách tách trích xuất và nối quan hệ, không lấy Graphify làm chuẩn đúng tuyệt đối hay thêm làm dependency. Chính sách của mình vẫn giới hạn theo Git. Tham chiếu [tài liệu module TypeScript](https://www.typescriptlang.org/docs/handbook/modules/reference.html).

## Phạm vi

- Hỗ trợ `.ts`, `.tsx`, `.mts`, `.cts`; giữ dữ kiện đọc được khi lỗi cú pháp có thể khôi phục, báo diagnostics và skipped.
- Hỗ trợ khai báo thường gặp: hàm, biến giữ hàm, class và thành viên, interface, type alias, enum, namespace. Giữ vị trí, quan hệ chứa, và ID cũ cho khai báo không đổi khi tương thích.
- Hỗ trợ import tương đối, import chỉ để chạy module, re-export tĩnh; kiểm tra alias named/default/namespace, barrel có export rõ, và các dạng đường dẫn thông dụng. Nối lời gọi trực tiếp trong phạm vi hoặc qua import; chỉ mở rộng receiver nếu có bằng chứng duy nhất và fixture kiểm chứng.
- Không đoán đích cho lời gọi mơ hồ, phụ thuộc cấu hình/gói, import chỉ dùng kiểu, member động hoặc tên bị che khuất. Cạnh `INFERRED` là suy luận tĩnh. Không thay compiler và không tuyên bố đã kiểm tra plugin cài trên host.

## Gate

Dùng nhiều module TS/TSX giả lập độc lập với kết quả đúng biết trước theo file, dòng, caller, target. Đếm riêng khai báo/import/lời gọi và ca âm; yêu cầu đủ ca bắt buộc, không có cạnh sai và ghi lý do unresolved. Kiểm tra lỗi cú pháp, phạm vi file, JSON lặp lại giống từng byte, query, C#/TS chung và regression đầy đủ. Chạy Graphify code-only trên cùng fixture và báo chính xác phạm vi so sánh. Reviewer độc lập kiểm tra bản cuối và chạy lại regression. Không đánh đồng fixture với kiểm tra công cụ trên repo thật.
