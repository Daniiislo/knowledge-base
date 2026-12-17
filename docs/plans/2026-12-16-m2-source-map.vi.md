# Kế hoạch mốc 2: Source map đa ngôn ngữ

> Dùng Superpowers executing-plans và test-driven development sau khi được duyệt. Làm cùng nhau từng bước. Sau khi xem code và kết quả chạy thật thì dừng, chờ trước khi làm bước tiếp theo.

**Spec:** [Source map đa ngôn ngữ](../specs/2026-12-16-m2-source-map-design.vi.md) · [Bản tiếng Anh](2026-12-16-m2-source-map.md)**Công cụ:** Python, binding Tree-sitter, grammar từng ngôn ngữ và trình chạy test có sẵn của Python. Rà soát và cố định phiên bản dependency trước khi cài trong môi trường riêng của project. Không cài, stage, commit hay push khi chưa có phê duyệt tương ứng.

| Bước | Xây gì | Kiểm tra trước khi đi tiếp |
| --- | --- | --- |
| 1 | Parse một file C# mẫu và lấy khai báo class, method; chưa dựng graph hay quét cây thư mục. | Đúng `class Session:1` và `method Hint:3`; bỏ qua hàm giả trong comment dòng 4. Giải thích grammar, parser, cây và trường có tên của node. |
| 2 | Parse một file TypeScript mẫu. Chọn grammar theo đuôi file và chuẩn hóa bản ghi. | Hai adapter xuất cùng trường; đuôi chưa hỗ trợ được báo rõ. Giải thích vì sao mỗi grammar có loại node khác nhau. |
| 3 | Liệt kê đường dẫn Git được phép và nối file với khai báo bằng định danh ổn định. | Loại đường dẫn chưa duyệt và đầu ra sinh tự động; không gộp hai khai báo trùng tên ở hai file. |
| 4 | Thêm import và vị trí gọi hàm, rồi phân giải đích được hỗ trợ trong một lượt riêng. | Lời gọi đã biết chỉ đúng đích và có dẫn chứng; không đoán khi mơ hồ, trùng tên hoặc thiếu đích. |
| 5 | Xuất graph JSON ổn định và index local. Bản đầu build lại thay vì cập nhật tăng dần. | Cùng đầu vào cho kết quả tương đương; test sửa, đổi tên và xóa không để lại dữ kiện cũ hay ghi đè trang đã duyệt. |
| 6 | Thêm tra theo symbol, hàm gọi vào, hàm được gọi và đường đi có hướng. | So sánh với revision Graphify đã chốt trên cùng file mẫu; kết quả mong đợi lấy từ source, không chỉ dựa vào việc hai tool có đồng ý nhau. |
| 7 | Nối công cụ vào `init`, bộ đọc local vào `ask`, rồi thử trên luồng và host đã duyệt. | Phiên mới trả lời câu hỏi thật với file/dòng; chạy lại sau một thay đổi được phép. Không gửi source thử nghiệm sang host chưa duyệt. |
| 8 | Sau khi truy vấn đã đúng, thêm báo cáo ngắn và trình xem graph local để tiến gần Graphify hơn. | Hai phần cùng đọc graph đã xuất; không bắt buộc mở giao diện để build hay truy vấn. |

## Bước 1: cách làm

- [ ] Xác minh đường dẫn và phiên bản Python chạy thật, rồi kiểm tra khả năng tương thích của binding và grammar C# chính thức. Không dùng alias PATH đang lỗi hay cài vào môi trường global.

- [ ] Đặt file mẫu nhỏ dưới `tests/fixtures/source-map/`, một test trong `tests/` và một module trích xuất C#. Chỉ tách phần dùng chung khi đến bước 2 có adapter thứ hai.

- [ ] Viết và chạy test trước cho danh sách khai báo đúng. Comment có hàm giả; số dòng tính từ 1 và chỉ đến nơi xuất hiện tên.

- [ ] Thêm phần nạp grammar, parse và đọc node tối thiểu để test qua. Giải thích từng lời gọi thư viện, chạy lại test và xem đầu ra thật.

- [ ] Dừng để review. Bước này chưa quét repo thử nghiệm, nối `init`, `ask`, đóng gói CLI hay thêm grammar thứ hai.
## Kiểm tra phát hành ở bước 7

- [ ] Build và đưa bộ tạo source map chạy độc lập vào plugin theo từng nền tảng hỗ trợ, kèm Python runtime, Tree-sitter và các grammar. Rà công cụ đóng gói khi đến bước này; chưa thêm vào bài parse đầu tiên.
- [ ] Cho `init` gọi chương trình đi kèm qua đường dẫn nằm trong plugin đã cài. Báo lỗi rõ nếu không hỗ trợ nền tảng; không tải dependency khi chạy.
- [ ] Trên máy sạch được hỗ trợ, chưa có Python hay Tree-sitter, cài plugin từ nguồn phát hành rồi chạy bộ tạo đi kèm khi ngắt mạng. Kiểm tra `init` riêng trong host thật với điều kiện phiên bình thường. Xác nhận người chỉ gọi `ask` không cần bộ chạy tạo map.
