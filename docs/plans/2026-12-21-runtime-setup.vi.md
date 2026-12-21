# Kế hoạch triển khai runtime setup

[Đặc tả](../specs/2026-12-21-runtime-setup.vi.md) · [Bản tiếng Anh](2026-12-21-runtime-setup.md)

1. Ráp plugin thử gọn và catalog ghim các gói Roslyn, Node, TypeScript riêng. Giữ khả năng chạy gói thử cũ.
2. Xác minh và lưu cache các gói độc lập với repo quét. Kiểm gói sai và điều kiện duyệt trước mọi thao tác ghi.
3. Nối yêu cầu công cụ dùng chung, kiểm tra máy/phạm vi và kế hoạch xin duyệt. Sau khi đồng ý (hoặc đã đủ công cụ), dùng cùng cơ chế kiểm cho init và dựng graph.
4. Kiểm đồng ý/từ chối, kế hoạch thay đổi, chạy lại và dùng lại cache, đích xuyên file chính xác trên fixture hỗn hợp, và chọn gói cho riêng C#. Chạy hồi quy, review độc lập; không mặc định commit hay phát hành.
