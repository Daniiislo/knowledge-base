# Nghiệm thu source map theo ngữ cảnh dự án

Trạng thái: đề xuất tiêu chí phát hành. Runner C# theo ngữ cảnh dự án vẫn đang thử nghiệm. Xem [bản tiếng Anh](2026-12-21-project-aware-source-map-acceptance.md).

Quét thành công chỉ chứng minh công cụ chạy được, chưa chứng minh nó tìm đúng đích nội bộ. Fixture và tổng số cạnh không thay thế việc đo trên dự án thật.

1. Cố định revision, phạm vi, phiên bản công cụ và cấu hình trước khi chỉnh. Xác minh đáp án cho lời gọi production liên file/liên project, overload, lời gọi bên ngoài và đích mơ hồ. Giữ riêng bộ đối chứng từ một repo thật khác; không công bố source hoặc đáp án riêng tư.
2. So trên cùng đầu vào: báo **đúng, sai, chưa xác định** trên đích nội bộ đã xác minh; tách production khỏi test và báo sai khi lời gọi ra ngoài hoặc mơ hồ. Báo lỗi khi thiếu ngữ cảnh. Tổng cạnh chỉ để chẩn đoán; khi so công cụ phải tính đến cách gộp cạnh.
3. Thử cài mới và chạy đúng setup/init. Không để mất cạnh đúng ở bộ đối chứng mà không giải thích được, không tạo cạnh sai ở các ca cần bảo vệ, và cảnh báo rõ khi thiếu ngữ cảnh. Báo riêng thời gian và điều kiện cài đặt.

## Ngữ cảnh theo adapter

- **C#:** kiểm target framework, reference assemblies, metadata package có sẵn, global usings, defines và tham chiếu project. Gom source phụ thuộc chỉ là phép thử, không tương đương biên project thật hoặc hỗ trợ code sinh tự động.
- **JS/TS/JSX/TSX/Vue:** thử biên project, tsconfig paths/references, package exports, đích chỉ có khai báo và các phiên bản Vue; thử cả khi có và thiếu cấu hình/thư viện.
- **Java và Python sau này:** ghi rõ module/classpath hoặc import roots, stubs và môi trường. Thử thiếu thư viện và các đích trùng tên gây mơ hồ.

Chỉ dùng metadata đã rà và references được duyệt. Không tự restore, build, chạy code dự án, chạy analyzer/generator hay gửi source ra ngoài. Giữ các đích chưa xác định trong kết quả.
