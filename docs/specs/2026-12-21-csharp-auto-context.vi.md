# Tự nhận diện ngữ cảnh C# trong setup

Cập nhật 2026-12-22: reference của package không còn bắt buộc phải có sẵn trên máy. Setup có thể đề xuất các lượt tải đã review để người dùng duyệt; xem [phần bổ sung về setup](2026-12-22-source-map-agent-utility.vi.md#bổ-sung-2026-12-22-setup-c-và-dữ-liệu-đúng-cho-vòng-đời).

Setup tạo bản đề xuất cho project C# kiểu SDK từ file project đã được Git theo dõi, import local dạng literal và metadata restore có sẵn. Không chạy MSBuild, restore, chạy target hay đọc source ngoài phạm vi. Framework pack và metadata package phải có sẵn tại vị trí local tin cậy. Nếu project có nhiều target, setup báo target được chọn; nếu thiếu dữ kiện hoặc dùng framework metadata thay đúng phiên bản package, setup báo trước khi quét. Các giả định của lượt quét một phần cần được duyệt; kế hoạch đổi thì duyệt cũ hết hiệu lực. Nếu không xác định được project sở hữu file, setup dừng thay vì âm thầm gộp tất cả file.

Nghiệm thu: cài candidate mới và dùng đúng phạm vi đã đo trên repo pilot, FluentValidation và Polly, không viết manifest bằng tay. repo pilot cần tạo map theo project từ metadata có sẵn. Repo công khai có giả định phải hiện câu hỏi trước khi tạo map; phép thử mới duyệt đề xuất để chạy. So đích gọi cụ thể và cạnh liên file với bản dùng manifest thủ công, đồng thời kiểm map cũ không bị ghi đè. Kiểm CLI tách riêng khỏi việc gọi skill trong app và phát hành.
