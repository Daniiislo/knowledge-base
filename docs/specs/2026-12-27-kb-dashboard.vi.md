# Trang Kiểm tra KB (trước gọi là dashboard)

Trạng thái: chủ dự án yêu cầu ngày 2026-12-27 sau khi xem bản phác. [Bản tiếng Anh](2026-12-27-kb-dashboard.md) là bản chuẩn.

[Kiến trúc sản phẩm](../PRODUCT_DESIGN.vi.md) không yêu cầu giao diện web ở bản đầu. Đây là một trang xem riêng tư, không bắt buộc, dành cho người bảo trì và người duyệt. Nó không thêm server, bản ghi mới hay nguồn sự thật mới.

Chủ dự án đổi tên thành **Kiểm tra KB** ngày 2026-12-27, vì source map cũng có một trang xem. Lệnh là `review-page`, trang của các quy tắc đã đăng là `review.html`. Trang này cho biết quy tắc có đúng không. [Bản đồ code](2026-12-27-whole-repository-kb.vi.md) cho biết code nối với nhau thế nào.

## Vấn đề và khả năng cho người dùng cuối

Bản nháp là một file JSON. Để đánh giá một quy tắc, người duyệt phải mở bản nháp, tìm từng địa chỉ, rồi mở riêng tài liệu và code. Khi có hàng chục quy tắc, ít người làm vậy cho mọi quy tắc.

**Khả năng cho người dùng cuối:** người duyệt mở một trang, thấy mỗi quy tắc nằm cạnh đoạn tài liệu và đoạn code mà nó trích dẫn, và thấy liên kết nào thiếu, hỏng hoặc mâu thuẫn.

## Đầu vào và đầu ra

`review-page --rules <catalog> <draft> --language <en|vi> --output <page.html>`

- Lặp lại `--rules` để hiển thị nhiều tính năng trên một trang.
- Đầu ra là một file HTML. File mở thẳng từ đĩa, không cần server và không tải gì từ mạng.
- Trang ghi lại trạng thái tại lúc tạo. Chạy lại lệnh sau khi có thay đổi.

## Các phần

| Phần | Trả lời câu hỏi |
| --- | --- |
| Tổng quan | Các kiểm tra tự động có đạt không? Bao nhiêu quy tắc dựa trên tài liệu, trên code, hoặc cả hai? Nguồn mâu thuẫn ở đâu, còn gì chưa rõ? |
| Quy tắc | Quy tắc này nói gì, và đoạn tài liệu, đoạn code nó trích dẫn nói chính xác điều gì? |
| Liên kết | Mục tài liệu nào và file code nào làm căn cứ cho quy tắc nào? |
| Nguồn | Mỗi file có còn đúng bản đã xem không? Trong mục đã trích dẫn, đoạn nào chưa có quy tắc nào dùng? |

## Quy tắc hiển thị trung thực

- Một trích dẫn chỉ hiện là tìm thấy khi file còn khớp mã băm đã ghi và địa chỉ có tồn tại.
- Khi file đã đổi hoặc không đọc được, trích dẫn của nó không hiện nội dung. Nội dung hiện tại có thể không còn là căn cứ của quy tắc.
- Bản nháp lỗi vẫn tạo được trang, vì trang giúp tìm chỗ lỗi.
- Trang nói rõ các kiểm tra tự động không đánh giá được ý nghĩa. Trang không bao giờ gọi một quy tắc là đúng hoặc đã duyệt.
- Quy tắc không trích code được mô tả là "không trích code", không phải "chưa làm".

## An toàn

- Với bản nháp (`--rules`), trang chứa nội dung nguồn riêng tư. Lệnh từ chối ghi vào trong thư mục nguồn hoặc thư mục của công cụ này, và từ chối ghi đè file đã có. Trang của các quy tắc đã đăng theo mục [một thư mục](2026-12-27-whole-repository-kb.vi.md).
- Nội dung nguồn được nhúng dưới dạng dữ liệu và hiển thị dưới dạng chữ. Nó không thể thêm thẻ HTML hay script. Chính sách nội dung trong trang chặn mọi yêu cầu mạng.

## Chưa chứng minh

- Duyệt, sửa hoặc từ chối quy tắc ngay trên trang.
- Trạng thái của snapshot đã xuất bản, hoặc so sánh giữa hai phiên bản.
- Độ phủ source map của từng repo.
- Bất kỳ kết luận nào về ý nghĩa hay độ đầy đủ của quy tắc.

## Tiêu chí chấp nhận

1. Test bằng dữ liệu giả bao phủ từng quy tắc hiển thị, nội dung nguồn có ý đồ xấu, hai tính năng trên một trang và cả hai ngôn ngữ.
2. Với hai bản nháp riêng tư, mọi trích dẫn trên trang khớp với nội dung được đọc độc lập từ file.
3. Bốn phần chạy được trong trình duyệt ở cửa sổ rộng và hẹp, chế độ sáng và tối, không có lỗi trong console.
