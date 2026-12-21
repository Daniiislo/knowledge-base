# Kế hoạch tích hợp Vue SFC compiler

Xem [đặc tả](../specs/2026-12-21-vue-compiler-integration.vi.md) và [bản tiếng Anh](2026-12-21-vue-compiler-integration.md).

1. Giữ đầu ra hiện tại làm mốc cho dữ kiện đang hỗ trợ. Thêm batch adapter chọn compiler theo phiên bản rõ ràng; kiểm qua CLI dựng graph, vị trí byte gốc và từ chối file ngoài phạm vi.
2. Ráp các dependency đã duyệt riêng theo phiên bản Vue. Dùng chung Node và TypeScript với JS/TS; runner init chọn rõ bộ Vue đã cài và báo thiếu trước khi ghi graph.
3. Kiểm hai phiên bản Vue với fixture hợp lệ, động, lỗi cú pháp và ngoài phạm vi. Chạy lại phạm vi public theo commit; chấm đích đúng, sai, chưa nối, và so riêng những cạnh đã hỗ trợ trước đây. Kiểm đầu ra lặp lại giống nhau.
4. Review an toàn và hồi quy độc lập. Chỉ gỡ bộ đọc cũ nếu qua các tiêu chí đã nêu. Báo riêng phần gọi qua host chưa xác minh, phiên bản chưa hỗ trợ và khoảng trống còn lại. Không commit hay phát hành trong kế hoạch này.
