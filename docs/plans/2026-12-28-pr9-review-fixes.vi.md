# Sửa lỗi review PR: liên kết HTTP

[Bản tiếng Anh có thẩm quyền](2026-12-28-pr9-review-fixes.md).

Phạm vi chủ sở hữu đã cho phép: review các finding hiện có, sửa lỗi được xác nhận và commit lên nhánh PR hiện tại. Bản sửa có giới hạn này tuân theo [kiến trúc sản phẩm](../PRODUCT_DESIGN.md), [quyết định bố trí](../decisions/2026-12-18-source-map-layout.md) và [spec liên kết HTTP đã duyệt](../specs/2026-12-28-cross-repository-links.md). Không thay thế thiết kế đã chấp nhận.

## Khả năng và hợp đồng

Người dùng lần theo request HTTP tới handler thực tế mà không nhận kết luận chắc chắn sai. Reader JavaScript và Go nhận mã nguồn synthetic được phép và xuất method/base/path; linker nhận map hoàn chỉnh và xuất một cạnh có căn cứ hoặc danh sách ứng viên chưa xác định. Giữ provenance và cách ly repository. Các kiểm tra này không chứng minh tổng hợp tri thức, bằng chứng tài liệu, nghiệm thu dự án riêng hay lệnh trong host đã cài plugin.

## Finding và thứ tự triển khai

1. **P2, finding hiện có:** giữ route tĩnh có thể thắng route tham số khi request động. So sánh đầy đủ thứ hạng ưu tiên; loại ứng viên đã bị route chắc chắn lấn át. Kiểm tra giao nhau động/tĩnh, các segment phía sau và request cố định.
2. **P2, finding hiện có:** giữ ranh giới base/URL Axios qua thay thế tham số wrapper. Ghép đường dẫn tương đối bằng một dấu slash và mặc định bỏ base cho URL tuyệt đối. Kiểm tra cả hai ranh giới slash, base có path, URL tuyệt đối và wrapper.
3. **P2, finding bổ sung:** áp dụng đúng ngữ nghĩa thư viện chuẩn Go cho phần text cố định của `TrimSpace`, `TrimLeft`, `TrimRight` và `QueryEscape`. Phân biệt prefix/suffix và giữ bất định cho text động. Kiểm tra chính xác path xuất ra.
4. **Tính di động của test:** ghi input scan synthetic bằng LF, khớp fixture checkout. Không nới kiểm tra digest để chấp nhận khác biệt newline.
5. Chạy test compiler/link tập trung, tester độc lập xác minh và controller review diff; chỉ stage batch này rồi commit/push lên nhánh hiện tại. Không merge hay release.

## Kiểm tra tham chiếu

Đã xem Graphify v0.9.129, commit `10e7522ede1b4ddd1421bdc6c710988dfe9bc35a`, `graphify/cross_repo_calls.py`: bằng chứng chưa resolve được lưu lại và chỉ nối khi đích không mơ hồ. Bản sửa giữ nguyên điều kiện đó; routing HTTP và ngữ nghĩa URL Axios/Go được xử lý riêng theo adapter. Không sao chép implementation upstream. Không chạy so sánh runtime với Graphify. Đã đọc Axios `lib/core/buildFullPath.js` và `lib/helpers/combineURLs.js` để đối chiếu URL tuyệt đối và ghép slash.

## Checkpoint

- Test ưu tiên route trên bản gốc tái hiện cả hai liên kết chắc chắn sai; regression Axios mới thất bại với helper gốc.
- Windows phát hiện hai test fixture lỗi do input scan CRLF nhưng byte checkout LF. Ghi LF tường minh loại bỏ lỗi mà không đổi điều kiện digest của reader.
- Controller kiểm tra trên Windows với Python 3.14.6, Node 24.18.1, TypeScript 6.0.3 và Go 1.26.12: suite cross-repository pass 41 test; các regression Axios và Go mở rộng cuối cùng cũng pass khi chạy riêng. Batch adapter pass 6 và hợp đồng source-map pass 2; kiểm tra cú pháp JavaScript và build Go helper pass. Cả hai regression compiler đều fail trên implementation gốc trước khi sửa.
- Tester độc lập: plugin pass 11, view pass 18, CLI pass 2 và navigation pass 20; Go adapter pass 66, skip 3 test chỉ dành cho POSIX; JSX compiler pass 9, skip 2 test cần staged bundle. Review diff cuối không phát hiện lỗi chặn.
- Đã hoàn tất các bản sửa trong plan. Chưa kiểm tra: toàn bộ suite repository, scan dự án riêng, lệnh trong host đã cài plugin, compiler bundle plugin đã stage, render trình duyệt và đối chiếu runtime Graphify. Không thêm hoặc nâng cấp dependency; dùng tool có sẵn trên máy. Bước tiếp theo: commit và push batch này lên nhánh PR hiện tại.
