# Báo cáo kiểm chứng điều hướng Markdown

Chỉ đọc .md UTF-8 được phép, tối đa 256 KiB. Tool ghi tiêu đề ATX cấp ngoài đơn giản và link nội tuyến tương đối đủ bằng chứng. Chỉ nối fragment GitHub đơn giản khi tập tiêu đề đích rõ; tài liệu có tiêu đề trùng, phức tạp hoặc không xác nhận được không xuất dữ kiện anchor. Tiêu đề Unicode thuần vẫn được lưu, không suy đoán fragment của trình render. Đây không phải ingest văn bản, render HTML hoặc tổng hợp nghiệp vụ. Không mở link ngoài.

## Bằng chứng

- Sáu file fixture (năm Markdown, một C#) cho 14 nút, bảy liên kết Markdown chính xác và tám cạnh contains. Test kiểm tra vị trí byte BOM/CRLF, code nội tuyến nhiều dòng, code fence, vùng HTML thô, ảnh có nhãn lồng, phạm vi đường dẫn và fragment mơ hồ.
- Graphify 0.9.130 code-only trên đúng sáu file này bỏ năm tài liệu và tạo hai nút code, một cạnh contains. Không chạy trích xuất ngữ nghĩa bằng LLM. Đây chỉ là so sánh chế độ code-only, không kết luận về chế độ xử lý tài liệu/tri thức của Graphify.
- README thật tại dòng 7, cột byte 15/50/87, trỏ tới Installation (tiêu đề tại 17:4), Product Design và Roadmap. Tiêu đề README tại 1:3. ROADMAP.md dòng 3, cột byte 18/65/134, trỏ tới Product Design, tài liệu quyết định kiến trúc và bản Việt. Chỉ đọc năm tài liệu thực tế được phép.
- Kết quả CI/Bash trước đó giống từng byte so với base 63a4f41 (SHA-256 23b5627a2a7e01e4b1a82629bef37e7324fe2fcb2a0b181f7d808d99b5d4b58a).

- Regression cuối: 134/134 trong 53,971 giây, gồm sáu test Markdown tập trung. Review độc lập đạt 15 ca riêng. Năm tài liệu thật được phép sinh 28 tiêu đề và tám liên kết; sáu liên kết và hai vị trí tiêu đề đều đúng theo đối chiếu. Hai lượt dựng giống từng byte, không bỏ file và không chẩn đoán.
