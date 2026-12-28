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

- Đã tái hiện và sửa cả ba finding của bot cùng bốn finding độc lập bổ sung. Regression thất bại trên bản gốc. Reviewer riêng không thấy blocker còn lại, bao gồm sửa chữa cuối cho khóa tính toán.
- Đã tích hợp `main` được duyệt tại `c2f7d5f`; xử lý conflict giữ matcher .NET đã review cùng các sửa Go/Axios hiện có. Không cài hoặc đổi dependency.
- Kiểm chứng Windows với SDK .NET 10 và reference assembly tin cậy hiện có: build helper thành công, không warning/error; cả 29 test route C# pass. Controller kiểm tra: suite HTTP sau tích hợp chạy 46 test, skip 10 test Go; class request JavaScript cuối pass 19 test; kiểm tra cú pháp JavaScript và diff pass. Tester độc lập chạy riêng hai regression cuối về phép gán qua ngoặc vuông, đều pass.
- Full suite độc lập báo 746 test, 98 error và 90 skip. Các error là lỗi khởi tạo Git do một test PDF phục hồi sai biến môi trường rỗng của harness trên Windows. Chuỗi tối thiểu cũng tái hiện trên `main`; đây không phải full suite xanh.
- Chạy khôi phục trong process không có cấu hình Git được chèn: cả 81 test bị chặn riêng lẻ pass; 17 class bị chặn mở rộng thành 124 test thực tế, 123 pass và một lỗi có sẵn: `test_kb_settling.SettlingTest.test_source_that_changes_during_the_pass_ends_it_and_keeps_the_records` (mong đợi `settle`, nhận `done`). Lỗi đó cũng tái hiện trên bản lưu `main`. Không tìm thấy regression mới.
- Skip: 73 test Go do thiếu runtime, 3 test chỉ dành cho POSIX, và 14 kiểm tra tùy chọn về compiler bundle, Vue, Poppler hoặc helper cũ. Chưa xác lập: tích hợp host đã cài, nghiệm thu dự án riêng, scan dự án thực mới, tương đương runtime Graphify hoặc cải thiện hiệu năng.
- Reviewer và tester độc lập đề xuất merge đợt sửa có giới hạn này với các giới hạn baseline nêu trên được công khai. Bản sửa đã publish lên PR hiện có, cả ba thread bot đã có phản hồi kèm bằng chứng và được resolve, GitHub báo trạng thái merge sạch cùng check hiện có đã pass. Comment sẵn sàng trên PR ghi revision bàn giao và giới hạn. Bước tiếp theo: chủ sở hữu quyết định merge; đợt này không merge hoặc release.
