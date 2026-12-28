# Sửa lỗi review PR: HTTP route .NET

[Bản tiếng Anh](2026-12-28-pr10-review-fixes.md) là bản chuẩn.

Trạng thái: chủ sở hữu đã cho phép review và sửa, bao gồm commit, push, trả lời và resolve thread review, cùng comment sẵn sàng merge khi đã kiểm chứng. Không được merge hoặc release.

Đợt sửa có giới hạn này tuân theo [kiến trúc sản phẩm](../PRODUCT_DESIGN.md), [quyết định bố cục](../decisions/2026-12-18-source-map-layout.md), [spec .NET](../specs/2026-12-28-dotnet-routes-and-requests.md) và [spec liên kết HTTP](../specs/2026-12-28-cross-repository-links.md). Giữ nguyên phạm vi đã duyệt, không thêm framework hoặc dependency.

## Khả năng và hợp đồng

Người dùng theo request tới đúng handler .NET mà không nhận sự chắc chắn sai. Reader nhận source tổng hợp đã duyệt và ngữ cảnh compiler, xuất route và HTTP call đã kiểm tra; linker nhận map hoàn chỉnh, xuất cạnh có bằng chứng hoặc ứng viên chưa xác định. Tổng hợp tri thức, tri thức từ tài liệu, nghiệm thu dự án riêng và lệnh trong host đã cài vẫn là các kiểm tra sản phẩm riêng.

## Thứ tự và nghiệm thu

1. Kiểm chứng ba finding hiện có của bot trên PR head. Tái dùng sửa lỗi ranh giới Axios đã review ở nhánh nền khi phù hợp; điều chỉnh ưu tiên route cho matcher .NET. Giữ ứng viên chưa chắc chắn có thể thắng ứng viên chắc chắn. Theo dõi phép gán thuộc tính qua ngoặc vuông theo hướng bảo thủ, không tin giá trị khởi tạo đã cũ.
2. Có một review độc lập cho phần .NET. Tái hiện finding bổ sung bằng fixture tổng hợp trước khi sửa có giới hạn; giữ hành vi đã duyệt và ghi nhận xung đột đáng kể.
   Các sửa chữa đã xác nhận: không kết luận chắc chắn cho message bị thay đổi; kế thừa `NonAction` và metadata route riêng; giữ prefix group của conventional controller; xếp hạng template tùy chọn gốc và tham số có constraint. Giá trị động chưa kiểm tra được constraint giữ trạng thái `uncertain_route`.
3. Build helper C# hiện có bằng SDK .NET 10 đã cài, ngoài repository. Chạy regression với compiler thật, linker và kiểm tra adapter lân cận. Tester độc lập kiểm tra batch cuối; phân biệt lỗi nền và skip với regression.
4. Review diff cuối, commit và push lên nhánh PR hiện có. Trả lời bằng bằng chứng trong từng thread đã sửa trước khi resolve. Kiểm tra remote head, review và check hiện tại trước khi kết luận sẵn sàng; báo blocker nếu chưa đủ bằng chứng.

## Đối chiếu tham chiếu

Đọc source Graphify v0.9.130 đã lưu, xác định bằng commit `8eb5e25e13da200fd8bef51aa07a45626f690acc`, file `extract.py`, trước khi sửa hành vi trích xuất. Ranh giới trích xuất chung hỗ trợ cách tách adapter; ghép HTTP route .NET chủ đích giữ quy tắc riêng của framework. Không sao chép code upstream và không tuyên bố tương đương runtime.

## Checkpoint

- Đã kiểm tra PR head: `27f72c0`. Chuyển checkout sạch từ nhánh tính năng nền sang nhánh PR hiện có.
- Nhánh nền đã có sửa lỗi route và Axios liên quan được review; matcher .NET cần điều chỉnh riêng.
- Review độc lập và chuẩn bị compiler đang chạy. Tiếp theo: regression, sửa lỗi đã xác nhận, kiểm chứng độc lập, rồi cập nhật PR.
- Đã tái hiện cả ba finding của bot và bốn finding độc lập bổ sung. Regression test thất bại trên bản gốc. Năm regression JavaScript/linker tập trung đã pass sau sửa; batch C# đang chờ kiểm chứng bằng helper build lại.
- PR tiên quyết đã merge vào `main`. Tích hợp baseline đã duyệt đó trước khi chạy suite cuối và quyết định sẵn sàng.
