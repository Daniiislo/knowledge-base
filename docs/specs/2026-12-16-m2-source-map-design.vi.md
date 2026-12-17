# Mốc 2: Source map đa ngôn ngữ

**Trạng thái:** Bản nháp để duyệt. Tài liệu này không cấp quyền triển khai hoặc cài dependency. [Bản tiếng Anh](2026-12-16-m2-source-map-design.md)

## Mục tiêu

Tự xây source mapper chạy local, lấy cảm hứng từ Graphify. Hướng tới khả năng dẫn đường trong code tương đương trên bộ ca và ngôn ngữ đã công bố, không chép code, dữ liệu, định dạng hay toàn bộ tính năng của Graphify.

## Thiết kế

Dùng Python và Tree-sitter. Chọn grammar theo loại file. Mỗi ngôn ngữ có quy tắc trích xuất khai báo và quan hệ riêng; scanner, schema, lưu trữ và truy vấn dùng chung. Bắt đầu với C# và TypeScript để test, không giới hạn ở hai ngôn ngữ đó. Adapter mới phải tuân cùng định dạng đầu ra. Parser đọc cú pháp; tìm đích tham chiếu qua nhiều file là bước khác.

Mỗi bản ghi khai báo có ngôn ngữ, loại, tên, đường dẫn tương đối và dòng tính từ 1. Graph bổ sung định danh ổn định, cạnh có hướng và loại, revision nguồn cùng vị trí dẫn chứng. Phân biệt điều thấy trong cú pháp, đích đã phân giải và tham chiếu chưa xác định được. Không nối nhầm vào symbol chỉ vì cùng tên, hay nói phân tích tĩnh chứng minh luồng runtime. File chưa hỗ trợ phải được báo rõ.

Chỉ quét các đường dẫn Git theo dõi và được phép. Không chạy code của project đích, đọc secret, gửi dữ liệu project, hay cài dependency nếu chưa được duyệt. Xuất graph JSON và index dẫn đường riêng với các trang đã duyệt. Với phạm vi nhỏ, build lại đầy đủ trước khi tối ưu chạy tăng dần; file đổi tên hay bị xóa không được để lại dữ kiện cũ.

## Nghiệm thu và phạm vi

- Bài local đầu tiên tìm được class và method trong một file mẫu, bỏ qua hàm giả trong comment và dùng số dòng đọc được. Chỉ xuất bản ghi khai báo.
- C# và TypeScript dùng cùng định dạng bản ghi. Test symbol trùng tên và lời gọi chưa xác định được. So sánh nơi định nghĩa, lời gọi vào/ra và đường nối với một revision Graphify cố định trên cùng bộ mẫu an toàn; đối chiếu từng kết quả với source. Ghi các ca chưa hỗ trợ và kiểm tra độ đúng trước khi nói về tốc độ.
- Trên luồng thực được duyệt, `init` đã cài phải sinh map hữu ích và `ask` local phải dẫn đúng source. Chạy lại sau thay đổi được phép phải bỏ dữ kiện cũ và giữ nguyên trang đã duyệt.
- Báo cáo graph và trình xem local là phần làm tiếp sau khi truy vấn đã đúng. `ask` từ xa, ingest tài liệu ngoài code, MCP, graph database và cập nhật tự động không thuộc mốc này. Các điều kiện kiểm tra host hiện có vẫn giữ nguyên.

## Đóng gói phát hành

Phát hành bộ tạo source map cùng plugin dưới dạng bộ chạy độc lập cho từng hệ điều hành và kiến trúc được hỗ trợ. Gói chứa chương trình, Python runtime, binding Tree-sitter và grammar tương ứng. Skill `init` chọn và chạy gói local; không được cài Python, tải package hay tải grammar trong lúc chạy. Báo rõ nền tảng không được hỗ trợ. Dùng `ask` để đọc KB đã xuất bản không cần bộ chạy tạo map.

Nghiệm thu: cài plugin trên máy sạch thuộc nền tảng hỗ trợ, chưa có Python hay Tree-sitter. Cài xong, ngắt mạng và kiểm tra bộ chạy đi kèm sinh map được. Sau đó kiểm tra gọi `init` rõ ràng trong host thật với điều kiện phiên làm việc bình thường. Môi trường Python để phát triển tách riêng với gói phát hành.
